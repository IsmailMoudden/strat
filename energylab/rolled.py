"""Roll-clean futures series: per-contract prices and the return of a position that rolls before expiry.

A continuous front series (CL=F) jumps on every roll: the jump is the gap between two contracts, not a price
move, and a backtest on it books that gap as P&L. This module builds what a trader would actually hold:

* EIA period (CL from 1983, HO from 1994, RB from 2005, to April 2024): ranks 1-4 from
  `energylab.data.eia_futures` are mapped to delivery months with the exchange expiry rule applied to the EIA
  trading days (so holidays are right); `shift_gain` checks it against the curve shape (after an expiry,
  today's c1-c2 is yesterday's c2-c3). The position holds the front contract and moves
  to the second contract `roll_before` trading days before the front's last trading day, so every daily return is
  the change of one and the same contract.
* After April 2024, and for BZ, only Yahoo's continuous front series is free (Yahoo drops expired contracts).
  There the returns on the calendar roll day and the day after are set to NaN (`clean` is False): they mix two
  contracts. Statistics skip them; P&L treats them as flat.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from energylab.contracts import future_expiry
from energylab.data import eia_futures, yahoo

ROLL_BEFORE = 5      # trading days before the front's last trading day at which the position moves to contract 2


def _calendar_rolls(index: pd.DatetimeIndex, symbol: str) -> list[int]:
    """Positions in ``index`` of the first trading day after each approximate calendar expiry (weekdays only,
    no holidays): used where the trading calendar is not known, i.e. for Yahoo continuous series."""
    out = []
    for y in range(index[0].year - 1, index[-1].year + 2):
        for m in range(1, 13):
            pos = index.searchsorted(pd.Timestamp(future_expiry(symbol, y, m)), side="right")
            if 0 < pos < len(index):
                out.append(int(pos))
    return sorted(set(out))


def _trading_expiry(index: pd.DatetimeIndex, symbol: str, year: int, month: int) -> int | None:
    """Position in ``index`` of the last trading day of the (year, month) contract, using ``index`` itself as
    the exchange calendar (EIA rows are trading days, so holidays are handled). CL: three trading days before
    the 25th of the prior month, or before the last trading day ahead of the 25th when the 25th is not one.
    HO/RB: last trading day of the prior month."""
    py, pm = (year - 1, 12) if month == 1 else (year, month - 1)
    rule_day = pd.Timestamp(py, pm, 25) if symbol == "CL" else pd.Timestamp(year, month, 1)
    if index[-1] < rule_day:
        return None  # the data ends before the rule can be applied: the expiry is not known yet
    if symbol == "CL":
        pos = int(index.searchsorted(pd.Timestamp(py, pm, 25), side="right")) - 1  # last day <= the 25th
        if pos < 0:
            return None
        pos -= 3
    elif symbol in ("HO", "RB"):
        pos = int(index.searchsorted(pd.Timestamp(year, month, 1), side="left")) - 1
        if pos < 0 or (index[pos].year, index[pos].month) != (py, pm):
            return None
    else:
        raise KeyError(symbol)
    return pos if 0 <= pos < len(index) - 1 else None


def shift_gain(df: pd.DataFrame) -> np.ndarray:
    """Diagnostic per day: how much better today's curve shape (c1-c2, c2-c3) matches yesterday's next spreads
    (c2-c3, c3-c4) than yesterday's same spreads. Clearly positive on the day after an expiry when the curve
    has shape; near zero on a flat curve, where a wrong mapping costs little anyway."""
    v = df[["c1", "c2", "c3", "c4"]].to_numpy(dtype=float)
    s = v[:, :-1] - v[:, 1:]
    prev = np.vstack([np.full((1, 3), np.nan), s[:-1]])
    same = np.abs(s[:, :2] - prev[:, :2])
    shifted = np.abs(s[:, :2] - prev[:, 1:3])
    ok = ~np.isnan(same) & ~np.isnan(shifted)
    n = ok.sum(axis=1)
    with np.errstate(invalid="ignore"):
        gain = (np.where(ok, same, 0).sum(axis=1) - np.where(ok, shifted, 0).sum(axis=1)) / n
    return np.where(n > 0, gain, np.nan)


def shift_days(df: pd.DataFrame, symbol: str) -> pd.DatetimeIndex:
    """First trading day of each new front contract (the day after an expiry), from the exchange rule applied
    to the trading days in ``df``."""
    idx = pd.DatetimeIndex(df.index)
    pos = set()
    for y in range(idx[0].year, idx[-1].year + 2):
        for m in range(1, 13):
            e = _trading_expiry(idx, symbol, y, m)
            if e is not None:
                pos.add(e + 1)
    return idx[sorted(pos)]


def front_months(df: pd.DataFrame, symbol: str) -> pd.Series:
    """Delivery month (year * 12 + month - 1) of rank 1 on each date: a counter that steps on every observed
    shift, anchored on the calendar's front month (most common offset, so a few odd days do not matter)."""
    idx = pd.DatetimeIndex(df.index)
    steps = pd.Series(idx.isin(shift_days(df, symbol)).astype(int), index=idx).cumsum()
    cal = []
    exp = sorted((pd.Timestamp(future_expiry(symbol, y, m)), y * 12 + m - 1)
                 for y in range(idx[0].year - 1, idx[-1].year + 3) for m in range(1, 13))
    edays = pd.DatetimeIndex([e[0] for e in exp])
    months = np.array([e[1] for e in exp])
    cal = months[np.clip(edays.searchsorted(idx, side="left"), 0, len(months) - 1)]
    base = pd.Series(cal - steps.to_numpy()).mode().iloc[0]
    return (steps + int(base)).rename("front")


def contract_prices(symbol: str) -> pd.DataFrame:
    """EIA settlements reshaped by contract: index date, one column per delivery month (year * 12 + month - 1),
    exchange units. Each contract appears while it is among ranks 1-4."""
    df = eia_futures.settlements(symbol)
    front = front_months(df, symbol)
    parts = []
    for k in (1, 2, 3, 4):
        s = df[f"c{k}"].dropna()
        parts.append(pd.DataFrame({"date": s.index, "month": front.loc[s.index].to_numpy() + k - 1,
                                   "price": s.to_numpy()}))
    long = pd.concat(parts, ignore_index=True).drop_duplicates(["date", "month"], keep="first")
    return long.pivot(index="date", columns="month", values="price").sort_index()


def month_label(symbol: str, month: int) -> str:
    """Delivery month index -> lab contract code, e.g. ("CL", 2024*12+2) -> "CLH24"."""
    from energylab.contracts import contract_code
    return contract_code(symbol, month // 12, month % 12 + 1)


def _eia_rolled(symbol: str, roll_before: int) -> pd.DataFrame:
    df = eia_futures.settlements(symbol)
    idx = pd.DatetimeIndex(df.index)
    front = front_months(df, symbol)
    prices = contract_prices(symbol)
    shift_pos = np.flatnonzero(idx.isin(shift_days(df, symbol)))
    # trading days until the front's last day: the next shift position minus one, minus today's position
    nxt = np.searchsorted(shift_pos, np.arange(len(idx)), side="right")
    last_day = np.where(nxt < len(shift_pos), shift_pos[np.minimum(nxt, len(shift_pos) - 1)] - 1, len(idx) + 10**6)
    held = front.to_numpy() + (last_day - np.arange(len(idx)) < roll_before).astype(int)
    px = prices.reindex(idx).to_numpy()
    col = {m: j for j, m in enumerate(prices.columns)}

    def price(i: int, month: int) -> float:
        j = col.get(month)
        return float(px[i, j]) if j is not None else float("nan")

    level = np.array([price(i, held[i]) for i in range(len(idx))])
    ret = np.full(len(idx), np.nan)
    for i in range(1, len(idx)):
        p0, p1 = price(i - 1, held[i - 1]), price(i, held[i - 1])
        if p0 > 0 and np.isfinite(p1):
            ret[i] = p1 / p0 - 1.0
    out = pd.DataFrame({"price": level, "ret": ret, "held": held, "front": front.to_numpy(),
                        "c1": df["c1"].to_numpy(), "c2": df["c2"].to_numpy()}, index=idx)
    out["clean"] = np.isfinite(out["ret"])
    out["source"] = "eia"
    return out


def _yahoo_rolled(symbol: str, start: str) -> pd.DataFrame:
    close = yahoo.history(symbol, start=start)["close"]
    close = close[close > 0]
    idx = pd.DatetimeIndex(close.index)
    ret = close.pct_change()
    bad = set()
    for pos in _calendar_rolls(idx, symbol):
        bad.update({pos, pos + 1})
    mask = np.isin(np.arange(len(idx)), sorted(bad))
    ret[mask] = np.nan
    out = pd.DataFrame({"price": close.to_numpy(), "ret": ret.to_numpy(), "held": np.nan, "front": np.nan,
                        "c1": close.to_numpy(), "c2": np.nan}, index=idx)
    out["clean"] = np.isfinite(out["ret"])
    out["source"] = "yahoo"
    return out


def rolled(symbol: str, roll_before: int = ROLL_BEFORE, yahoo_start: str = "2007-01-01") -> pd.DataFrame:
    """Daily roll-clean series for CL, HO, RB (EIA to April 2024, Yahoo after) or BZ/NG (Yahoo only).

    Columns: ``price`` (contract held, exchange units), ``ret`` (simple return of the position held at the
    previous close, NaN where it cannot be measured cleanly), ``clean``, ``source`` ("eia"/"yahoo"),
    ``held``/``front`` (delivery month indexes, EIA period only), ``c1``/``c2`` (rank prices, c2 EIA only).
    ``index_level`` is a back-adjusted total-return level (missing returns count as zero)."""
    sym = symbol.upper()
    if sym in ("CL", "HO", "RB"):
        eia = _eia_rolled(sym, roll_before)
        tail = _yahoo_rolled(sym, start=(eia.index[-1] - pd.Timedelta(days=10)).date().isoformat())
        tail = tail[tail.index > eia.index[-1]]
        if len(tail):
            tail.iloc[0, tail.columns.get_loc("ret")] = np.nan  # the splice day mixes two sources
            tail.iloc[0, tail.columns.get_loc("clean")] = False
        out = pd.concat([eia, tail])
    else:
        out = _yahoo_rolled(sym, start=yahoo_start)
    out["index_level"] = (1.0 + out["ret"].fillna(0.0)).cumprod()
    return out


def realized_vol(ret: pd.Series, window: int, min_frac: float = 0.7) -> pd.Series:
    """Annualised realized vol over the last ``window`` rows from the clean returns available (sqrt(252 x
    mean squared return)), NaN when fewer than ``min_frac`` of the rows are clean."""
    r2 = ret.pow(2)
    n = r2.notna().rolling(window).sum()
    mean = r2.rolling(window, min_periods=1).mean()
    return np.sqrt(252.0 * mean).where(n >= min_frac * window)


def forward_realized_vol(ret: pd.Series, horizon: int, min_frac: float = 0.7) -> pd.Series:
    """Realized vol over the next ``horizon`` rows (t+1 .. t+horizon), aligned on t: what is known at t+horizon
    about the period that follows t. Never use it as a feature."""
    return realized_vol(ret, horizon, min_frac).shift(-horizon)
