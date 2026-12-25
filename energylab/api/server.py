"""HTTP API behind the trading UI (web/). Thin JSON layer over the energylab modules.

Run with ``energylab ui`` (serves the built front end too) or ``uvicorn energylab.api.server:app``.
Market state is cached in memory for ``CACHE_TTL`` seconds; the underlying data layer has its own disk cache.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import math
import threading
import time
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from energylab.ai.tools import _clean
from energylab.analytics import greek_ladder, payoff_at_expiry, scenario_grid, trade_summary, value_trade
from energylab.contracts import PRODUCTS, future_expiry, option_expiry, parse_contract, year_fraction
from energylab.instruments import Leg, MarketSnapshot, Trade
from energylab.lab import DEFAULT_SYMBOLS
from energylab.volsurface import skew_metrics, smile_table

log = logging.getLogger(__name__)

CACHE_TTL = 15 * 60
WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"

app = FastAPI(title="energylab", version="0.2.0", docs_url="/api/docs", openapi_url="/api/openapi.json")


# ---------------------------------------------------------------- cache


class _Cache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float, Any]] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def get(self, key: str, build, ttl: float = CACHE_TTL):
        hit = self._data.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:  # one build per key at a time
            hit = self._data.get(key)
            if hit and time.time() - hit[0] < ttl:
                return hit[1]
            value = build()
            self._data[key] = (time.time(), value)
            return value

    def clear(self) -> None:
        self._data.clear()


cache = _Cache()


def _snapshot() -> MarketSnapshot:
    from energylab.data.snapshot import market_snapshot
    from energylab.lab import DEFAULT_SYMBOLS

    return cache.get("snapshot", lambda: market_snapshot(list(DEFAULT_SYMBOLS)))


def _surfaces() -> dict:
    from energylab.lab import default_surfaces

    snap = _snapshot()
    return cache.get(f"surfaces:{snap.asof}", lambda: default_surfaces(snap))


def _front(symbol: str) -> pd.DataFrame:
    from energylab.data import yahoo

    product = PRODUCTS[symbol]
    return cache.get(f"hist:{symbol}", lambda: yahoo.history(product.yahoo_continuous))


def _calendar() -> tuple[pd.DataFrame, dict]:
    """Calendar and same-tenor spreads from individual contracts, with their labels and legs."""
    from energylab.data import yahoo
    from energylab.monitor import calendar

    def build():
        return calendar.frame(dt.date.today(), lambda t: yahoo.history(t, start="2022-01-01")["close"])

    return cache.get("calendar", build)


def _spreads() -> pd.DataFrame:
    """Continuous-series spreads plus contract-based calendar spreads, one column each."""

    def build() -> pd.DataFrame:
        from energylab.lab import spread_frame

        sp = spread_frame()
        try:
            cal, _ = _calendar()
        except Exception as exc:  # noqa: BLE001 - calendar spreads are optional
            log.warning("calendar spreads unavailable: %s", exc)
            return sp
        return pd.concat([sp, cal], axis=1).sort_index() if not cal.empty else sp

    return cache.get("spreads", build)


def _meta(name: str) -> dict:
    """Label, unit, description and group of a spread column."""
    from energylab.monitor import SPREADS
    from energylab.monitor.calendar import CALENDARS

    d = SPREADS.get(name)
    if d is not None:
        return {"label": d.label, "unit": d.unit, "description": d.description, "group": d.group}
    if name in CALENDARS:
        m = _calendar()[1].get(name)
        if m:
            return m
        c = CALENDARS[name]
        return {"label": c.label, "unit": c.unit, "description": c.description, "group": c.group}
    return {"label": name, "unit": "", "description": "", "group": "Other"}


def _num(x) -> float | None:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _series(s: pd.Series, digits: int = 6) -> list[list]:
    s = s.dropna()
    return [[d.strftime("%Y-%m-%d"), round(float(v), digits)] for d, v in zip(s.index, s.values, strict=True)]


def _contract_key(c: str) -> tuple[int, int]:
    _, y, m = parse_contract(c)
    return y, m


# ---------------------------------------------------------------- market


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "time": dt.datetime.now().isoformat(timespec="seconds")}


@app.get("/api/market")
def market() -> dict:
    snap = _snapshot()
    products = []
    for symbol, product in PRODUCTS.items():
        contracts = sorted((c for c in snap.forwards if parse_contract(c)[0] == symbol), key=_contract_key)
        rows = []
        for c in contracts:
            _, y, m = parse_contract(c)
            oexp = option_expiry(symbol, y, m)
            rows.append({
                "contract": c, "forward": snap.forwards[c], "atm_vol": _num(snap.atm_vols.get(c)),
                "future_expiry": future_expiry(symbol, y, m).isoformat(), "option_expiry": oexp.isoformat(),
                "T": year_fraction(snap.asof, oexp),
            })
        ticker = None
        try:
            close = _front(symbol)["close"].dropna()
            if len(close) >= 2:
                last, prev = float(close.iloc[-1]), float(close.iloc[-2])
                ticker = {"last": last, "change": last - prev, "change_pct": last / prev - 1 if prev else None,
                          "date": close.index[-1].strftime("%Y-%m-%d"), "spark": _series(close.tail(60), 4)}
        except Exception as e:  # noqa: BLE001 - one bad symbol must not break the page
            log.warning("ticker %s: %s", symbol, e)
        products.append({
            "symbol": symbol, "name": product.name, "exchange": product.exchange, "unit": product.unit,
            "multiplier": product.multiplier, "currency": product.currency, "contracts": rows, "front": ticker,
        })
    return {"asof": snap.asof.isoformat(), "rate": snap.rate, "source": snap.source, "notes": snap.notes,
            "products": products, "cached_at": dt.datetime.now().isoformat(timespec="seconds")}


@app.post("/api/market/refresh")
def market_refresh() -> dict:
    cache.clear()
    return {"ok": True}


@app.get("/api/history/{symbol}")
def history(symbol: str, years: int = 3) -> dict:
    symbol = symbol.upper()
    if symbol not in PRODUCTS:
        raise HTTPException(404, f"unknown symbol {symbol}")
    df = _front(symbol)
    df = df[df.index >= df.index[-1] - pd.DateOffset(years=years)]
    cols = [c for c in ("open", "high", "low", "close") if c in df]
    bars = [
        {"t": d.strftime("%Y-%m-%d"), **{c: _num(r[c]) for c in cols}}
        for d, r in df[cols].dropna(subset=["close"]).iterrows()
    ]
    return {"symbol": symbol, "bars": bars}


# ---------------------------------------------------------------- trade


class TradeIn(BaseModel):
    name: str = "structure"
    legs: list[Leg] = Field(min_length=1)
    days: int = Field(default=0, ge=0, le=3650, description="Horizon for the scenario matrix, calendar days")


def _trade(body: TradeIn) -> Trade:
    snap = _snapshot()
    missing = sorted({leg.contract for leg in body.legs} - set(snap.forwards))
    if missing:
        raise HTTPException(422, f"no forward price for {', '.join(missing)}")
    return Trade(name=body.name, legs=body.legs)


def _range(trade: Trade, snap: MarketSnapshot, surf: dict) -> float:
    """Half-width of the spot axis: about 2.5 standard deviations to the last expiry, clamped."""
    first = trade.legs[0]
    vol = first.vol or snap.atm_vols.get(first.contract) or 0.35
    T = max(year_fraction(snap.asof, trade.last_expiry), 7 / 365)
    return float(np.clip(2.5 * vol * math.sqrt(T), 0.06, 0.6))


@app.post("/api/trade/analyze")
def analyze_trade(body: TradeIn) -> dict:
    trade = _trade(body)
    snap, surf = _snapshot(), _surfaces()
    table = value_trade(trade, snap, surf)
    summary = trade_summary(trade, snap, surf)

    w = _range(trade, snap, surf)
    F0 = snap.forwards[trade.legs[0].contract]
    strikes = [leg.strike / snap.forwards[leg.contract] - 1 for leg in trade.legs if leg.strike]
    shifts = np.unique(np.round(np.concatenate([np.linspace(-w, w, 201), [s for s in strikes if abs(s) <= w]]), 10))

    expiry = payoff_at_expiry(trade, snap, shifts, surf)
    offset = 0.0
    if summary["pnl_basis"] == "entry":
        offset = float((expiry["pnl_vs_entry"] - expiry["pnl_vs_mark"]).iloc[0])
    ladder = greek_ladder(trade, snap, surf, shifts)
    days_to_first = max((trade.first_expiry - snap.asof).days, 0)
    mid_days = days_to_first // 2
    mid = scenario_grid(trade, snap, surf, shifts, (0,), (mid_days,)) if mid_days > 0 else None

    payoff = {
        "underlying": trade.legs[0].contract,
        "forward": F0,
        "x": (F0 * (1 + shifts)).round(6).tolist(),
        "shift": shifts.tolist(),
        "expiry": (expiry["pnl"]).round(2).tolist(),
        "today": (ladder["pnl"] + offset).round(2).tolist(),
        "mid": None if mid is None else (mid["pnl"] + offset).round(2).tolist(),
        "mid_days": mid_days,
        "basis": summary["pnl_basis"],
        "strikes": sorted({float(leg.strike) for leg in trade.legs if leg.strike and leg.contract == trade.legs[0].contract}),
    }
    ladder_out = {
        "x": payoff["x"],
        **{k: ladder[k].round(4).tolist() for k in ("delta_lots", "gamma", "vega", "theta", "vanna", "volga", "charm")},
    }

    # scenario matrix: spot x vol at the requested horizon
    steps = np.array([-1, -0.75, -0.5, -0.3, -0.15, 0, 0.15, 0.3, 0.5, 0.75, 1.0])
    spot_s = np.round(steps * w, 4)
    vol_s = (-0.10, -0.05, -0.02, 0.0, 0.02, 0.05, 0.10)
    days = min(body.days, days_to_first)
    grid = scenario_grid(trade, snap, surf, spot_s, vol_s, (days,))
    matrix = [[float(grid[(grid.spot_shift == s) & (grid.vol_shift == v)]["pnl"].iloc[0]) + offset for s in spot_s]
              for v in vol_s]

    smiles = []
    for contract in sorted({leg.contract for leg in trade.legs if leg.kind != "future"}, key=_contract_key):
        s = surf.get(contract)
        F = snap.forwards[contract]
        sym, y, m = parse_contract(contract)
        T = year_fraction(snap.asof, option_expiry(sym, y, m))
        if s is None or T <= 0:
            continue
        tab = smile_table(s, F, T, n=61, width=min(0.9, max(0.25, 3 * float(s.vol(F, F, T)) * math.sqrt(T))))
        smiles.append({
            "contract": contract, "forward": F, "T": T,
            "strike": tab["strike"].round(4).tolist(), "vol": tab["vol"].round(5).tolist(),
            "delta": tab["delta"].round(4).tolist(),
            "metrics": {k: _num(v) for k, v in skew_metrics(s, F, T).items()},
            "legs": [{"strike": leg.strike, "kind": leg.kind, "quantity": leg.quantity}
                     for leg in trade.legs if leg.contract == contract and leg.strike],
        })

    legs = _clean(table.iloc[:-1].to_dict(orient="records"))
    for row, leg in zip(legs, trade.legs, strict=True):
        row["expiry"] = leg.expiry.isoformat()
        row["multiplier"] = leg.multiplier
    return {
        "asof": snap.asof.isoformat(),
        "summary": _clean(summary),
        "legs": legs,
        "total": _clean(table.iloc[-1].to_dict()),
        "payoff": payoff,
        "ladder": ladder_out,
        "scenarios": {"spot_shift": spot_s.tolist(), "spot": (F0 * (1 + spot_s)).round(4).tolist(),
                      "vol_shift": list(vol_s), "days": days, "max_days": days_to_first, "pnl": _clean(matrix)},
        "smiles": smiles,
    }


class BacktestIn(TradeIn):
    years: int = Field(default=10, ge=1, le=20)
    hold_days: int = Field(default=0, ge=0, le=365)
    iv_rv_ratio: float = Field(default=1.10, gt=0.2, lt=5)
    cost_per_lot: float = Field(default=0.0, ge=0)
    entry_every: Literal["M", "W"] = "M"


def _describe_template(t) -> str:
    parts = []
    for leg in t.legs:
        what = "fut" if leg.kind == "future" else f"{leg.kind} {leg.moneyness:.0%}"
        ahead = f" M+{leg.months_ahead}" if leg.months_ahead else ""
        parts.append(f"{leg.quantity:+g} {what}{ahead}")
    return f"{t.symbol} · " + ", ".join(parts) + f" · {t.tenor_days}d tenor · moneyness vs entry forward"


@app.post("/api/trade/backtest")
def backtest(body: BacktestIn) -> dict:
    from energylab.backtest import RealizedVolModel, StructureTemplate, backtest_structure

    trade = _trade(body)
    snap = _snapshot()
    try:
        template = StructureTemplate.from_trade(trade, snap)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    px = _front(trade.legs[0].symbol)["close"].dropna()
    start = px.index[-1] - pd.DateOffset(years=body.years)
    res = backtest_structure(template, px, RealizedVolModel(px, iv_rv_ratio=body.iv_rv_ratio),
                             entry_every=body.entry_every, hold_days=body.hold_days or None,
                             cost_per_lot=body.cost_per_lot, start=start)
    trades = res.trades.copy()
    for c in ("entry_date", "exit_date"):
        if c in trades:
            trades[c] = pd.to_datetime(trades[c]).dt.strftime("%Y-%m-%d")
    equity = res.equity
    dd = equity - equity.cummax()
    return {
        "template": _describe_template(template),
        "equity": _series(equity, 2),
        "drawdown": _series(dd, 2),
        "underlying": _series(px[px.index >= start], 4),
        "stats": _clean(res.stats),
        "trades": _clean(trades.to_dict(orient="records")),
        "assumptions": res.assumptions,
        "params": _clean(res.params),
    }


# ---------------------------------------------------------------- monitor


def _prices() -> tuple[pd.DataFrame, pd.Series | None]:
    from energylab.lab import eurusd, front_prices

    return cache.get("prices", lambda: (front_prices(), eurusd("2015-01-01")))


def _legs(name: str) -> tuple[pd.Series, pd.Series] | None:
    """The long and short sides of a spread in USD units, for the dynamic hedge-ratio model."""
    from energylab.monitor import SPREADS
    from energylab.monitor.spreads import _fill, _is_eur

    d = SPREADS.get(name)
    prices, fx = _prices()
    if d is None or any(c not in prices for c in d.legs):
        return None
    index = prices[list(d.legs)].dropna(how="all").index
    y = pd.Series(0.0, index=index)
    x = pd.Series(0.0, index=index)
    for col, coef in d.legs.items():
        leg = _fill(prices[col], index)
        if _is_eur(col):
            if fx is None:
                return None
            leg = leg * _fill(fx, index)
        if coef > 0:
            y = y + coef * leg
        else:
            x = x - coef * leg
    return y.dropna(), x.dropna()


def _skips() -> dict[str, pd.DatetimeIndex]:
    """Roll days of every continuous spread: the first trading day after an expiry of any of its legs, when
    the front-month series switch contract. Calendar spreads are built from named contracts: no rolls."""
    from energylab.edge import roll_days
    from energylab.monitor import SPREADS

    def build() -> dict:
        sp = _spreads()
        return {name: roll_days(sp[name].dropna().index, list(SPREADS[name].legs))
                for name in sp.columns if name in SPREADS and sp[name].notna().any()}

    return cache.get("skips", build)


def _comparable_now(name: str, asof: pd.Timestamp, offsets: dict[str, int]) -> tuple[float, str] | None:
    """Today's value of a continuous spread recomputed from the live curve with every leg at the spread's
    usual delivery-month offset (the earliest such months still trading), with a label of the months."""
    from energylab.contracts import contract_code
    from energylab.edge import leg_fronts
    from energylab.monitor import SPREADS
    from energylab.monitor.spreads import _is_eur

    d = SPREADS[name]
    fronts = leg_fronts(pd.DatetimeIndex([asof]), list(d.legs)).iloc[0]
    if set(fronts.index) != set(d.legs) or set(offsets) != set(d.legs):
        return None
    base = max(int(fronts[sym]) - offsets[sym] for sym in d.legs)
    snap = _snapshot()
    fx, total, labels = None, 0.0, []
    for sym, coef in d.legs.items():
        y, m = divmod(base + offsets[sym], 12)
        code = contract_code(sym, y, m + 1)
        f = snap.forwards.get(code)
        if f is None:
            return None
        labels.append(code)
        if _is_eur(sym):
            if fx is None:
                _, fxs = _prices()
                if fxs is None or fxs.dropna().empty:
                    return None
                fx = float(fxs.dropna().iloc[-1])
            f = f * fx
        total += coef * f
    return total, "/".join(labels)


def _levels() -> dict[str, dict]:
    """For each continuous spread: the comparable level series (dates when the legs' front contracts sit at
    their usual delivery-month offset, plus today's value at that offset from the curve when they do not
    today), the share of comparable dates and a note for the card."""
    from energylab.edge import comparable_days
    from energylab.monitor import SPREADS

    def build() -> dict:
        sp = _spreads()
        out = {}
        for name in sp.columns:
            if name not in SPREADS:
                continue
            s = sp[name].dropna()
            if s.empty:
                continue
            ok, offsets = comparable_days(s.index, list(SPREADS[name].legs))
            lv = s[ok.to_numpy()]
            note, today = None, None
            if not bool(ok.iloc[-1]):
                now = _comparable_now(name, s.index[-1], offsets)
                if now is not None:
                    today = {"value": now[0], "contracts": now[1]}
                    lv = pd.concat([lv, pd.Series([now[0]], index=[s.index[-1]])])
                    note = (f"the front contracts are not at their usual month offset today; the level and z-scores use "
                            f"{now[1]} ({now[0]:.2f}) against past dates at the usual offset")
                else:
                    note = "the front contracts are not at their usual month offset today and the curve is unavailable"
            three = s.index[-1] - pd.DateOffset(years=3)
            share = len(lv[lv.index >= three]) / max(len(s[s.index >= three]), 1)
            out[name] = {"level": lv, "share": share, "note": note, "today": today,
                         "comparable_today": bool(ok.iloc[-1]), "offsets": offsets}
        return out

    return cache.get("levels", build)


def _level_skip(lv: pd.Series, s: pd.Series, skip) -> pd.DatetimeIndex:
    """Dates of the comparable-level series whose previous observation is not the previous trading day
    (a gap where the fronts differed), plus roll days: AR(1) pairs ending on them are not one-day moves."""
    from energylab.monitor import stats

    return stats.level_gaps(lv, s.index).union(skip if skip is not None else pd.DatetimeIndex([]))


def _z_window(name: str) -> int:
    """About one year of comparable observations."""
    if _is_calendar(name):
        return CAL_Z_WINDOW
    lv = _levels().get(name)
    return max(int(round(252 * lv["share"])), 60) if lv else 252


def _scorecards() -> dict:
    from energylab.monitor import models

    sp = _spreads()
    skips = _skips()
    levels = _levels()
    out = {}
    for name in sp.columns:
        if sp[name].notna().sum() < 260:
            continue
        if _is_calendar(name):
            kw = {"z_window": CAL_Z_WINDOW, "seasonal": False}
        else:
            lv = levels.get(name)
            kw = {"z_window": _z_window(name), "level": lv["level"] if lv else None}
        out[name] = _clean(models.scorecard(sp[name], skip=skips.get(name), **kw))
    return out


CAL_Z_WINDOW = 63  # calendar spreads: z over 3 months, since a single contract pair drifts with time to expiry


def _is_calendar(name: str) -> bool:
    from energylab.monitor.calendar import CALENDARS

    return name in CALENDARS


@app.get("/api/monitor")
def monitor() -> dict:
    from energylab.monitor import stats

    sp = _spreads()
    cards = cache.get("scorecards", _scorecards)
    skips = _skips()
    levels = _levels()
    rows = []
    for name in sp.columns:
        s = sp[name].dropna()
        if len(s) < 30:
            continue
        skip = skips.get(name)
        m = _meta(name)
        cal = _is_calendar(name)
        zw = _z_window(name)
        lvinfo = levels.get(name)
        lv = lvinfo["level"] if lvinfo else s
        rows.append({
            "name": name, "label": m["label"], "unit": m["unit"], "description": m["description"],
            "group": m["group"], "legs": m.get("legs"), "start": s.index[0].strftime("%Y-%m-%d"),
            "last": float(lv.iloc[-1]), "date": s.index[-1].strftime("%Y-%m-%d"),
            "last_continuous": float(s.iloc[-1]), "level_note": lvinfo["note"] if lvinfo else None,
            "comparable_share": lvinfo["share"] if lvinfo else 1.0,
            "chg_1d": _num(s.iloc[-1] - s.iloc[-2]), "chg_5d": _num(s.iloc[-1] - s.iloc[-6]) if len(s) > 6 else None,
            "z_1y": _num(stats.rolling_z(lv, zw, min_periods=min(60, zw)).iloc[-1]), "z_window": zw,
            "z_seasonal": None if cal else _num(stats.seasonal_z(lv).iloc[-1]),
            "pct_1y": _num(stats.percentile_rank(lv, zw).iloc[-1]),
            "half_life": _num(stats.half_life(lv.tail(zw), _level_skip(lv, s, skip))),
            "rv_20": _num(stats.realized_vol(s, 20, kind="diff", skip=skip).iloc[-1]),
            "roll_today": bool(skip is not None and s.index[-1] in skip),
            "spark": _series(s.tail(120), 4),
            "model": cards.get(name),
        })
    rows.sort(key=lambda r: -((r["model"] or {}).get("state", {}).get("priority") or 0))
    flags = [{"name": f.name, "severity": f.severity, "metric": f.metric, "value": _num(f.value),
              "message": f.message.replace(f.name, _meta(f.name)["label"], 1) if f.message.startswith(f.name) else f.message,
              "date": f.date.isoformat()} for f in _flags(sp, skips, levels)]
    return {"spreads": rows, "flags": flags}


def _flags(sp: pd.DataFrame, skips: dict, levels: dict) -> list:
    """Flags on continuous spreads (roll days skipped, comparable levels) and on calendar spreads (3-month
    z-score, no seasonal check: one contract pair has no multi-year seasonal history)."""
    from energylab.monitor import scan

    cal = [c for c in sp.columns if _is_calendar(c)]
    cont = [c for c in sp.columns if c not in cal]
    out = scan(sp[cont], skip=skips, levels={k: v["level"] for k, v in levels.items()})
    if cal:
        out += scan(sp[cal], config={"z_window": CAL_Z_WINDOW, "pct_window": CAL_Z_WINDOW, "seasonal_z": float("inf")})
    order = {"alert": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda f: (order[f.severity], f.name, f.metric))


def _vol_watch() -> list[dict]:
    from energylab.monitor import ml, models, stats

    out = []
    for sym in DEFAULT_SYMBOLS:
        try:
            px = _front(sym)["close"].dropna()
        except Exception:  # noqa: BLE001 - a missing source must not break the page
            continue
        if len(px) < 300:
            continue
        rv = stats.realized_vol(px, 20)
        rv60 = stats.realized_vol(px, 60)
        lr = np.log(px.where(px > 0)).diff()
        hf = ml.har_forecast(px.tail(1500))
        reg = models.current_regime(lr)
        out.append({
            "symbol": sym, "name": PRODUCTS[sym].name, "last": float(px.iloc[-1]),
            "rv_20": _num(rv.iloc[-1]), "rv_60": _num(rv60.iloc[-1]),
            "rv_pct": _num(stats.percentile_rank(rv.dropna(), 252 * 3).iloc[-1]),
            "rv_med_3y": _num(rv.tail(756).median()),
            "har_5d": _num(hf["har_vol"].iloc[-1]) if len(hf) else None,
            "har_skill": _clean(hf.attrs.get("summary", {}).get("models")) if len(hf) else None,
            "regime": reg, "spark": _series(rv.dropna().tail(250), 4),
        })
    return out


@app.get("/api/monitor/vol")
def monitor_vol() -> dict:
    return {"products": cache.get("volwatch", _vol_watch)}


def _curve_spread(codes: list[str], f: list[float], i: int) -> dict | None:
    if i >= len(f):
        return None
    return {"label": f"{codes[0]}-{codes[i]}", "value": f[0] - f[i], "pct": (f[0] - f[i]) / f[0] * 100}


@app.get("/api/monitor/curve")
def monitor_curve() -> dict:
    snap = _snapshot()
    rows = []
    for sym in DEFAULT_SYMBOLS:
        codes = sorted((c for c in snap.forwards if c[:-3] == sym), key=_contract_key)
        if len(codes) < 2:
            continue
        f = [snap.forwards[c] for c in codes]

        m12 = _curve_spread(codes, f, min(11, len(f) - 1))
        shape = "backwardation" if f[0] > f[min(5, len(f) - 1)] else "contango"
        if len(f) >= 6 and (f[0] - f[1]) * (f[1] - f[min(5, len(f) - 1)]) < 0:
            shape += " (kinked)"
        rows.append({"symbol": sym, "name": PRODUCTS[sym].name, "front": f[0], "contracts": codes,
                     "curve": f, "m1m2": _curve_spread(codes, f, 1), "m1m6": _curve_spread(codes, f, 5), "m1m12": m12, "shape": shape})
    return {"asof": str(snap.asof), "products": _clean(rows)}


@app.get("/api/monitor/{name}")
def monitor_detail(name: str, years: int = 5) -> dict:
    from energylab.monitor import models, stats

    sp = _spreads()
    if name not in sp:
        raise HTTPException(404, f"unknown spread {name}")
    s = sp[name].dropna()
    start = s.index[-1] - pd.DateOffset(years=years)
    win = _z_window(name)
    lvinfo = _levels().get(name)
    lv = lvinfo["level"] if lvinfo else s
    mean, std = lv.rolling(win, min_periods=min(60, win)).mean(), lv.rolling(win, min_periods=min(60, win)).std()
    cut = lambda x: x[x.index >= start]  # noqa: E731
    meta = _meta(name)
    cal = _is_calendar(name)
    zw = win
    skip = _skips().get(name)
    kal = None
    legs = _legs(name)
    if legs is not None:
        k = models.kalman_hedge(*legs)
        if len(k):
            kal = {"beta": _series(cut(k["beta"]), 4), "z": _series(cut(k["z"]).clip(-6, 6), 3),
                   "beta_last": _num(k["beta"].iloc[-1]), "beta_1y": _num(k["beta"].tail(252).mean()),
                   "static": 1.0}
    return {
        "name": name, "label": meta["label"], "unit": meta["unit"], "description": meta["description"],
        "group": meta["group"], "legs": meta.get("legs"),
        "series": _series(cut(lv), 4), "series_continuous": _series(cut(s), 4),
        "level_note": lvinfo["note"] if lvinfo else None, "comparable_share": lvinfo["share"] if lvinfo else 1.0,
        "mean": _series(cut(mean), 4), "upper": _series(cut(mean + 2 * std), 4), "lower": _series(cut(mean - 2 * std), 4),
        "z": _series(cut(stats.rolling_z(lv, zw, min_periods=min(60, zw))), 3), "z_window": zw,
        "z_seasonal": [] if cal else _series(cut(stats.seasonal_z(lv)), 3),
        "adf": _clean(stats.adf(stats.spliced(s, skip).tail(252))),
        "half_life": _num(stats.half_life(lv.tail(win), _level_skip(lv, s, skip))),
        "seasonal": _clean(models.seasonal_range(lv)),
        "ou_path": _clean(models.ou_path(lv, window=win, skip=_level_skip(lv, s, skip))), "kalman": kal,
        "roll_days": [d.strftime("%Y-%m-%d") for d in (skip if skip is not None else []) if d >= start],
        "model": cache.get("scorecards", _scorecards).get(name),
    }


@app.get("/api/monitor/{name}/ml")
def monitor_ml(name: str, years: int = 5) -> dict:
    from energylab.monitor import ml

    sp = _spreads()
    if name in sp:
        from energylab.monitor import stats

        s = sp[name].dropna()
        rets = stats.clean_changes(s, _skips().get(name))  # roll-day changes are contract switches
    elif name.upper() in PRODUCTS:
        s = _front(name.upper())["close"].dropna()
        rets = np.log(s.where(s > 0)).diff()
    else:
        raise HTTPException(404, f"unknown series {name}")
    start = s.index[-1] - pd.DateOffset(years=years)
    rg = ml.regimes(rets.dropna())
    feats = pd.DataFrame({"ret": rets, "absret": rets.abs(), "vol20": rets.rolling(20).std()}).dropna()
    an = ml.anomalies(feats)
    label = rg.iloc[:, 0].reindex(s.index)
    keep = s.index >= start
    regime = [[d.strftime("%Y-%m-%d"), None if pd.isna(v) else int(v)] for d, v in zip(s.index[keep], label[keep], strict=True)]
    out = {"name": name, "series": _series(s[keep], 4), "regime": regime,
           "anomaly": _series(an[an.index >= start], 4), "har": None}
    if name.upper() in PRODUCTS:
        hf = ml.har_forecast(s)
        out["har"] = {"summary": _clean(hf.attrs.get("summary", {})),
                      "forecast": {c: _series(hf[c][hf.index >= start], 4) for c in hf.columns if c.endswith("_vol")}}
    return out


# ---------------------------------------------------------------- stochastic models

SEASONAL = ("NG", "HO", "RB", "TTF")


def _fits(symbol: str) -> dict:
    from energylab import stochastic as st

    return cache.get(f"fits:{symbol}", lambda: st.analyse(_front(symbol)["close"].dropna(), symbol))


def _curve_inputs(symbol: str) -> tuple[list[str], list[float], list[float]]:
    snap = _snapshot()
    codes = sorted((c for c in snap.forwards if c[:-3] == symbol), key=_contract_key)
    T = [year_fraction(snap.asof, future_expiry(symbol, *parse_contract(c)[1:])) for c in codes]
    return codes, T, [snap.forwards[c] for c in codes]


def _models(symbol: str) -> dict:
    from energylab import stochastic as st
    from energylab.monitor import stats

    px = _front(symbol)["close"].dropna()
    a = _fits(symbol)
    f = a["fits"]
    since = px.index[-1] - pd.DateOffset(years=3)
    cut = lambda x: x[x.index >= since]  # noqa: E731
    codes, T, F = _curve_inputs(symbol)
    phase = [(parse_contract(c)[2] - 0.5) / 12 for c in codes] if symbol in SEASONAL else None
    curve = st.fit_schwartz_curve(T, F, phase) if codes else None
    if curve:
        curve["contracts"] = [c for c, t, p in zip(codes, T, F, strict=True) if t > 0 and p > 0]
    hr = st.vol_horse_race(a["returns"])
    g = f["garch"]
    mk = f["markov"]
    markov = {"error": mk["error"]} if "error" in mk else {
        **{k: v for k, v in mk.items() if k not in ("filtered", "smoothed")},
        "filtered": _series(cut(mk["filtered"]), 3), "smoothed": _series(cut(mk["smoothed"]), 3)}
    rv = stats.realized_vol(px, 20)
    return _clean({
        "symbol": symbol, "name": PRODUCTS[symbol].name, "unit": PRODUCTS[symbol].unit,
        "last": float(px.iloc[-1]), "date": px.index[-1].strftime("%Y-%m-%d"), "n": a["n"], "start": a["start"],
        "ranking": a["ranking"], "gbm": f["gbm"], "t": f["t"], "ou": f["ou"],
        "merton": {k: v for k, v in f["merton"].items() if k != "daily"},
        "garch": {**{k: v for k, v in g.items() if k not in ("cond_vol", "std_resid")},
                  "cond_vol": _series(cut(g["cond_vol"]), 4)},
        "markov": markov, "curve": curve, "rv20": _series(cut(rv), 4),
        "horse": {"rows": hr["rows"], "test_start": hr["test_start"], "n": hr["n"],
                  "series": {k: _series(v.tail(500), 4) for k, v in hr["series"].items()},
                  "realised": _series(hr["realised"].tail(500), 4)},
    })


@app.get("/api/models/{symbol}")
def models_view(symbol: str) -> dict:
    sym = symbol.upper()
    if sym not in PRODUCTS:
        raise HTTPException(404, f"unknown product {symbol}")
    return cache.get(f"models:{sym}", lambda: _models(sym))


@app.get("/api/models/{symbol}/simulate")
def models_simulate(symbol: str, model: str = "garch_fhs", horizon: int = 63,
                    levels: str = "", drift: bool = False, paths: int = 4000) -> dict:
    from energylab import stochastic as st

    sym = symbol.upper()
    if sym not in PRODUCTS:
        raise HTTPException(404, f"unknown product {symbol}")
    horizon = int(min(max(horizon, 5), 504))
    paths = int(min(max(paths, 500), 20000))
    try:
        lv = [float(x) for x in levels.split(",") if x.strip()]
    except ValueError as exc:
        raise HTTPException(422, "levels must be comma-separated numbers") from exc
    a = _fits(sym)
    s0 = float(_front(sym)["close"].dropna().iloc[-1])
    try:
        out = st.simulate(model, s0, horizon, a["fits"], a["returns"], n_paths=paths, levels=lv, drift=drift)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _clean(out)


# ---------------------------------------------------------------- sources of return


def _carry_now(symbol: str) -> float | None:
    codes, T, F = _curve_inputs(symbol)
    pts = [(t, f) for t, f in zip(T, F, strict=True) if t > 20 / 365 and f > 0]
    if len(pts) < 2:
        return None
    (t1, f1), (t2, f2) = pts[0], pts[1]
    return math.log(f1 / f2) / (t2 - t1) if t2 > t1 else None


def _edge() -> dict:
    from energylab import edge

    rows = []
    for sym in DEFAULT_SYMBOLS:
        try:
            px = _front(sym)["close"].dropna()
        except Exception:  # noqa: BLE001
            continue
        if len(px) < 500:
            continue
        for r in edge.outright_sources(px, sym, _carry_now(sym)):
            rows.append({"instrument": sym, "name": PRODUCTS[sym].name, "kind": "Outright", **r})
    from energylab.monitor.spreads import SPREADS

    sp = _spreads()
    closes: dict[str, pd.Series] = {}
    for name in sp.columns:
        s = sp[name].dropna()
        if len(s) < 260:
            continue
        if _is_calendar(name):
            continue  # one contract pair: its history mixes time to expiry with market moves
        m = _meta(name)
        legs = SPREADS[name].legs if name in SPREADS else {}
        unit_cost = pd.Series(0.0, index=s.index)
        for sym, coef in legs.items():
            if sym not in closes:
                try:
                    closes[sym] = _front(sym)["close"].dropna()
                except Exception:  # noqa: BLE001
                    closes[sym] = pd.Series(dtype=float)
            px = closes[sym].reindex(s.index).ffill()
            unit_cost = unit_cost + abs(coef) * edge.COST.get(sym, edge.DEFAULT_COST) * px.fillna(px.mean())
        o = edge.spread_source(s, symbols=tuple(legs), unit_cost=unit_cost)
        for r in (o["mr"], o["trend"]):
            rows.append({"instrument": name, "name": m["label"], "kind": m["group"], **r})
    edge.holm(rows)
    for r in rows:
        r["score"] = edge.score(r)
        eq = r.pop("equity")
        eq = eq[eq.index >= eq.index[-1] - pd.DateOffset(years=5)] if len(eq) else eq
        r["equity"] = [round(float(v), 4) for v in eq.values]
    rows.sort(key=lambda r: -r["score"])
    return _clean({"rows": rows, "target_vol": edge.TARGET_VOL, "costs": edge.COST})


@app.get("/api/edge")
def edge_view() -> dict:
    return cache.get("edge", _edge)


# ---------------------------------------------------------------- news


@app.get("/api/news")
def news(q: str = "crude oil OR natural gas OR OPEC OR refinery", days: int = 7, limit: int = 60) -> dict:
    from energylab.data import news as news_mod

    df = cache.get(f"news:{q}:{days}", lambda: news_mod.fetch(q, days=days, max_items=limit), ttl=600)
    items = _clean(df.head(limit).to_dict(orient="records")) if len(df) else []
    for item, ts in zip(items, df.head(limit).get("published", []), strict=False):
        item["published"] = pd.Timestamp(ts).isoformat() if pd.notna(ts) else None
    return {"items": items, "query": q}


# ---------------------------------------------------------------- AI


def _ai_available() -> bool:
    import os

    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()


@app.get("/api/ai/status")
def ai_status() -> dict:
    from energylab.ai.analyst import MODEL

    return {"available": _ai_available(), "model": MODEL}


class ParseIn(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


@app.post("/api/ai/parse")
def ai_parse(body: ParseIn) -> dict:
    from energylab.ai.analyst import parse_trade

    try:
        trade, parsed = parse_trade(body.text, _snapshot())
    except (ValidationError, ValueError) as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001 - surface API/auth errors to the UI
        raise HTTPException(502, f"{type(e).__name__}: {e}") from e
    return {"trade": trade.model_dump(), "assumptions": parsed.assumptions,
            "clarifications": parsed.clarifications_needed}


class AnalyzeIn(TradeIn):
    question: str | None = None
    language: str = "Français"
    thesis: str | None = None


@app.post("/api/ai/analyze")
async def ai_analyze(body: AnalyzeIn) -> StreamingResponse:
    """Server-sent events: ``tool`` for each tool call, ``done`` with the report, ``error`` on failure."""
    from energylab.ai.analyst import analyze
    from energylab.ai.tools import LabSession

    trade = _trade(body)
    trade.thesis = body.thesis
    session = LabSession(trade=trade, snapshot=_snapshot(), surfaces=_surfaces())
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def emit(kind: str, data: dict) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, (kind, data))

    def on_message(message) -> None:
        for block in message.content:
            if getattr(block, "type", None) == "tool_use":
                emit("tool", {"name": block.name, "input": block.input})

    def run() -> None:
        try:
            res = analyze(session, body.question, body.language, on_message=on_message)
            emit("done", {"report": res.report, "model": res.model, "stop_reason": res.stop_reason,
                          "usage": res.usage, "tool_calls": len(res.tool_calls)})
        except Exception as e:  # noqa: BLE001
            emit("error", {"message": f"{type(e).__name__}: {e}"})

    threading.Thread(target=run, daemon=True).start()

    async def stream():
        while True:
            kind, data = await queue.get()
            yield f"event: {kind}\ndata: {json.dumps(data, default=str)}\n\n"
            if kind in ("done", "error"):
                break

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


# ---------------------------------------------------------------- static front end

if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        file = WEB_DIST / path
        return FileResponse(file if path and file.is_file() else WEB_DIST / "index.html")
