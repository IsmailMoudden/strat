"""Structure replay and signal backtests.

`backtest_structure` answers "what would this kind of trade have done historically?". Option values are
MODEL-PRICED (Black-76 with a VolModel) on a continuous front-month series. Nothing here is an
executable return; see `BacktestResult.assumptions`.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, model_validator

from energylab.backtest._series import clean_prices, to_day
from energylab.backtest.stats import summary, trade_stats
from energylab.backtest.vol_models import VolModel
from energylab.contracts import get_product
from energylab.instruments import LegKind, MarketSnapshot, Trade
from energylab.pricing import black76

DAYS_PER_MONTH = 30
TRADE_COLUMNS = ["entry_date", "exit_date", "entry_value", "exit_value", "costs", "pnl", "min_pnl", "max_pnl",
                 "entry_F", "exit_F", "entry_vol", "exit_reason"]
SIGNAL_COLUMNS = ["entry_date", "exit_date", "direction", "pnl"]


class TemplateLeg(BaseModel):
    kind: LegKind
    months_ahead: int = Field(default=0, ge=0, description="Delivery months after the trade's earliest leg")
    moneyness: float | None = Field(default=None, gt=0, description="K/F at entry; None for futures")
    quantity: float = Field(description="Signed lots")

    @model_validator(mode="after")
    def _rules(self) -> TemplateLeg:
        if self.kind != "future" and self.moneyness is None:
            raise ValueError("option legs need a moneyness")
        if self.kind == "future" and self.moneyness is not None:
            raise ValueError("futures legs take no moneyness")
        if self.quantity == 0:
            raise ValueError("quantity must be non-zero")
        return self


class StructureTemplate(BaseModel):
    """A trade described relative to the market, so it can be re-struck at any historical date."""

    legs: list[TemplateLeg] = Field(min_length=1)
    tenor_days: int = Field(gt=0, description="Calendar days to the first option (else first future) expiry")
    name: str = "structure"
    symbol: str | None = None

    @classmethod
    def from_trade(cls, trade: Trade, snap: MarketSnapshot) -> StructureTemplate:
        if len(trade.symbols) != 1:
            raise ValueError(f"a structure replay uses one underlying; trade spans {trade.symbols}")
        first_month = min(y * 12 + m for y, m in (leg.delivery for leg in trade.legs))
        legs = []
        for leg in trade.legs:
            moneyness = None
            if leg.kind != "future":
                forward = snap.forwards.get(leg.contract)
                if forward is None or forward <= 0:
                    raise ValueError(f"snapshot needs a positive forward for {leg.contract}")
                moneyness = leg.strike / forward
            y, m = leg.delivery
            legs.append(TemplateLeg(kind=leg.kind, months_ahead=y * 12 + m - first_month,
                                    moneyness=moneyness, quantity=leg.quantity))
        options = [leg for leg in trade.legs if leg.kind != "future"]
        tenor = (min(leg.expiry for leg in options or trade.legs) - snap.asof).days
        if tenor <= 0:
            raise ValueError(f"first expiry is not after the snapshot date {snap.asof}")
        return cls(legs=legs, tenor_days=tenor, name=trade.name, symbol=trade.symbols[0])

    def leg_days(self, leg: TemplateLeg) -> int:
        """Calendar days from entry to this leg's expiry (~30 days per delivery month)."""
        reference = min((x.months_ahead for x in self.legs if x.kind != "future"), default=0)
        return self.tenor_days + DAYS_PER_MONTH * (leg.months_ahead - reference)


@dataclass
class BacktestResult:
    """equity is cumulative P&L (money) by date; trades is one row per position."""

    equity: pd.Series
    trades: pd.DataFrame
    stats: dict
    assumptions: list[str] = field(default_factory=list)
    params: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """JSON-serialisable digest (without the daily series and trade list)."""
        return {"stats": self.stats, "assumptions": self.assumptions, "params": self.params}


def _entry_positions(index: pd.DatetimeIndex, entry_every: str | int, start, end) -> list[int]:
    if isinstance(entry_every, str):
        if entry_every.upper() != "M":
            raise ValueError("entry_every must be 'M' or a positive number of trading days")
        month = index.year * 12 + index.month
        chosen = np.flatnonzero(np.r_[True, np.diff(month) != 0])
    else:
        if entry_every < 1:
            raise ValueError("entry_every must be 'M' or a positive number of trading days")
        first = 0 if start is None else index.searchsorted(to_day(start))
        chosen = np.arange(first, len(index), int(entry_every))
    return [int(i) for i in chosen
            if (start is None or index[i] >= to_day(start)) and (end is None or index[i] <= to_day(end))]


def _resolve_multiplier(template: StructureTemplate, multiplier: float | None) -> float:
    if multiplier is not None:
        return float(multiplier)
    if template.symbol is None:
        raise ValueError("pass multiplier= or set template.symbol")
    return get_product(template.symbol).multiplier


def backtest_structure(
    template: StructureTemplate,
    underlying: pd.Series,
    vol_model: VolModel,
    entry_every: str | int = "M",
    hold_days: int | None = None,
    cost_per_lot: float = 0.0,
    start: dt.date | str | None = None,
    end: dt.date | str | None = None,
    multiplier: float | None = None,
    rate: float = 0.0,
) -> BacktestResult:
    """Enter the structure repeatedly on a continuous series and mark it daily.

    hold_days is in calendar days; exit is at min(hold_days, first expiry). `start`/`end` bound the
    ENTRY dates (a position opened before `end` runs to its normal exit). Positions whose exit lies
    beyond the data are left out. `entry_value`/`exit_value` are the structure's model value in money
    (futures legs are worth 0 at entry), so pnl = exit_value - entry_value - costs.
    """
    if hold_days is not None and hold_days < 1:
        raise ValueError("hold_days must be >= 1")
    prices = clean_prices(underlying)
    index, values = prices.index, prices.to_numpy()
    mult = _resolve_multiplier(template, multiplier)
    has_options = any(leg.kind != "future" for leg in template.legs)
    expires = hold_days is None or hold_days >= template.tenor_days
    horizon = template.tenor_days if expires else hold_days
    lots = sum(abs(leg.quantity) for leg in template.legs)

    daily = np.zeros(len(index))
    open_count = np.zeros(len(index), dtype=int)
    rows: list[dict] = []
    skipped = {"incomplete": 0, "no_vol": 0, "non_positive_price": 0}
    first_used, last_used = len(index), -1

    for i in _entry_positions(index, entry_every, start, end):
        entry, F0 = index[i], values[i]
        target = entry + pd.Timedelta(days=horizon)
        # Complete only if no business day remains between the end of the data and the target date.
        if i + 1 >= len(index) or (
            index[-1] < target
            and np.busday_count(index[-1].date() + dt.timedelta(days=1), target.date() + dt.timedelta(days=1)) > 0
        ):
            skipped["incomplete"] += 1
            continue
        if F0 <= 0:
            skipped["non_positive_price"] += 1
            continue
        entry_vol = float(vol_model.vol(entry.date(), F0, F0, template.tenor_days / 365.0))
        if has_options and not np.isfinite(entry_vol):
            skipped["no_vol"] += 1
            continue

        j = max(int(index.searchsorted(target, side="right")) - 1, i + 1)
        dates, path = index[i : j + 1], values[i : j + 1]
        elapsed = (dates - entry).days.to_numpy()
        value = np.zeros(len(path))  # structure value in money
        for leg in template.legs:
            if leg.kind == "future":
                value += leg.quantity * mult * (path - F0)
                continue
            K = leg.moneyness * F0
            T = np.maximum(template.leg_days(leg) - elapsed, 0) / 365.0
            if expires and template.leg_days(leg) <= template.tenor_days:
                T[-1] = 0.0  # settle at intrinsic even if the expiry date itself is not a trading day
            sigma = np.array([
                vol_model.vol(d.date(), F, K, t) if t > 0 else 0.0
                for d, F, t in zip(dates, path, T, strict=True)
            ])
            value += leg.quantity * mult * np.asarray(black76(path, K, T, sigma, rate, leg.kind))

        side_cost = cost_per_lot * lots
        pnl_path = value - value[0] - side_cost
        pnl_path[-1] -= side_cost
        daily[i] += pnl_path[0]
        daily[i + 1 : j + 1] += np.diff(pnl_path)
        open_count[i:j] += 1
        first_used, last_used = min(first_used, i), max(last_used, j)
        rows.append({
            "entry_date": entry, "exit_date": index[j],
            "entry_value": float(value[0]), "exit_value": float(value[-1]),
            "costs": float(2 * side_cost), "pnl": float(pnl_path[-1]),
            "min_pnl": float(pnl_path.min()), "max_pnl": float(pnl_path.max()),
            "entry_F": float(F0), "exit_F": float(path[-1]),
            "entry_vol": entry_vol if np.isfinite(entry_vol) else None,
            "exit_reason": "expiry" if expires else "hold",
        })

    trades = pd.DataFrame(rows, columns=TRADE_COLUMNS)
    used = slice(first_used, last_used + 1) if rows else slice(0, 0)
    flows = pd.Series(daily[used], index=index[used])
    stats = summary(flows)
    stats["trades"] = trade_stats(trades)
    stats["max_open_positions"] = int(open_count.max()) if rows else 0
    params = {
        "template": template.model_dump(), "entry_every": entry_every, "hold_days": hold_days,
        "cost_per_lot": float(cost_per_lot), "multiplier": mult, "rate": float(rate),
        "start": None if start is None else str(to_day(start).date()),
        "end": None if end is None else str(to_day(end).date()),
        "data_start": str(index[0].date()) if len(index) else None,
        "data_end": str(index[-1].date()) if len(index) else None,
        "vol_model": type(vol_model).__name__, "skipped_entries": skipped,
    }
    return BacktestResult(flows.cumsum().rename("equity"), trades, stats,
                          _structure_assumptions(template, vol_model, cost_per_lot, rate), params)


def _structure_assumptions(template, vol_model, cost_per_lot, rate) -> list[str]:
    describe = getattr(vol_model, "describe", None)
    out = [
        "MODEL-PRICED replay: no historical option prices are used, so these are not executable returns "
        "or a record of any real trade.",
        describe() if describe else f"Option vols come from the user-supplied model {type(vol_model).__name__}.",
        "Every leg is priced on the same continuous front-month series; delivery months differ only in time "
        "to expiry (about 30 days each). The futures curve (contango/backwardation) is not modelled.",
        "Roll treatment: none. Price jumps at front-month rolls in the continuous series are booked as P&L, "
        "although a holder of one contract would not earn them.",
        "Strikes are reset at each entry as the template's K/F times that day's price.",
        f"European Black-76 (real listed options may be American), discount rate {rate:g}; no financing, "
        "margin, or exchange holiday calendar.",
        "Entries and exits at the daily close with no lag; no bid/ask spread or market impact. "
        f"Cost of {cost_per_lot:g} per lot per side, charged on entry and on exit (including expiry).",
        "Entries overlap and are recorded independently: trades are not independent samples, and equity "
        "adds the P&L of all open positions without a capital or risk limit.",
        "Entries without enough history for the vol model, or not closed by the end of the data, are left out.",
    ]
    if len({leg.months_ahead for leg in template.legs}) > 1:
        out.append(
            "WARNING: this structure spans several delivery months. Calendar spread risk is NOT captured: "
            "offsetting futures in different months show zero P&L here."
        )
    return out


def backtest_signal(
    prices: pd.Series | pd.DataFrame,
    position: pd.Series,
    lag: int = 1,
    cost: float = 0.0,
    multiplier: float = 1.0,
) -> BacktestResult:
    """P&L of a position series on a price or spread series (price differences, so levels may be <= 0).

    A position decided at t is held from t+lag: it earns multiplier * position[t] * (P[t+lag] - P[t+lag-1]).
    lag=1 assumes a fill at the very close that produced the signal; use lag=2 for next-close execution.
    `cost` is money per unit of turnover and includes closing the last position on the final date
    (stats["turnover"] * cost is the total cost). Position dates between price dates are carried forward.
    """
    if lag < 1:
        raise ValueError("lag must be >= 1 (lag=0 would look ahead)")
    p = clean_prices(prices)
    pos = pd.Series(position, dtype=float).copy()
    pos_index = pd.DatetimeIndex(pos.index)
    if pos_index.tz is not None:
        pos_index = pos_index.tz_localize(None)
    pos.index = pos_index.normalize()
    pos = pos.fillna(0.0).sort_index(kind="stable")
    pos = pos[~pos.index.duplicated(keep="last")]
    pos = pos.reindex(pos.index.union(p.index)).ffill().reindex(p.index).fillna(0.0)

    held = pos.shift(lag).fillna(0.0).to_numpy()
    previous = np.r_[0.0, held[:-1]] if len(held) else held
    turnover = np.abs(held - previous)
    gross = held * p.diff().fillna(0.0).to_numpy() * multiplier
    net = gross - cost * turnover
    if len(net):
        turnover_total = float(turnover.sum() + abs(held[-1]))
        net[-1] -= cost * abs(held[-1])
    else:
        turnover_total = 0.0

    trades = _signal_trades(p.index, held, gross, cost)
    flows = pd.Series(net, index=p.index)
    stats = summary(flows)
    stats["trades"] = trade_stats(trades)
    stats["turnover"] = turnover_total
    assumptions = [
        "Research P&L on the supplied series, not executable returns: no bid/ask, market impact, margin or financing.",
        f"Position decided at t is held from t+{lag}; fills are at daily closes.",
        f"Cost of {cost:g} per unit of turnover, including closing the final position.",
        "If the series is a continuous front-month or a spread of them, roll jumps are booked as P&L.",
        "Sharpe and other ratios assume 252 periods per year (daily data).",
    ]
    params = {"lag": int(lag), "cost": float(cost), "multiplier": float(multiplier),
              "data_start": str(p.index[0].date()) if len(p) else None,
              "data_end": str(p.index[-1].date()) if len(p) else None}
    return BacktestResult(flows.cumsum().rename("equity"), trades, stats, assumptions, params)


def _signal_trades(index: pd.DatetimeIndex, held: np.ndarray, gross: np.ndarray, cost: float) -> pd.DataFrame:
    """One row per run of same-sign position. entry_date is the close at which it was established."""
    rows: list[dict] = []
    current: dict | None = None
    previous = 0.0
    for t, h in enumerate(held):
        if np.sign(h) != np.sign(previous):
            if current is not None:
                current["pnl"] -= cost * abs(previous)
                rows.append(current)
                current = None
            if h != 0:
                current = {"entry_date": index[max(t - 1, 0)], "exit_date": index[t],
                           "direction": int(np.sign(h)), "pnl": -cost * abs(h)}
        elif h != 0:
            current["pnl"] -= cost * abs(h - previous)
        if current is not None:
            current["exit_date"] = index[t]
            current["pnl"] += float(gross[t])
        previous = h
    if current is not None:
        current["pnl"] -= cost * abs(previous)
        rows.append(current)
    return pd.DataFrame(rows, columns=SIGNAL_COLUMNS)
