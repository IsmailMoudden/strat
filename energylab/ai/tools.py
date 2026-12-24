"""Lab tools shared by the Claude analyst (tool runner) and the MCP server.

Every tool is a plain function returning a JSON string (compact, truncated) so it can be handed to an LLM.
A `LabSession` holds the trade under analysis and the market state, so tools need few arguments.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from energylab.instruments import MarketSnapshot, Trade

log = logging.getLogger(__name__)
MAX_CHARS = 12_000


def _clean(obj: Any) -> Any:
    """Make numpy / pandas / dates JSON-serialisable and round floats."""
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, pd.DataFrame):
        if not isinstance(obj.index, pd.RangeIndex):
            obj = obj.reset_index()
        return _clean(obj.to_dict(orient="records"))
    if isinstance(obj, pd.Series):
        return _clean(obj.to_dict())
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if math.isnan(f) or math.isinf(f) else round(f, 6)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, (dt.date, dt.datetime, pd.Timestamp)):
        return obj.isoformat()[:10]
    return obj


def to_json(obj: Any, max_chars: int = MAX_CHARS) -> str:
    s = json.dumps(_clean(obj), default=str, separators=(",", ":"))
    if len(s) > max_chars:
        s = s[:max_chars] + '..."[truncated]"'
    return s


@dataclass
class LabSession:
    """Mutable analysis context: the trade, its market snapshot, surfaces and cached artefacts."""

    trade: Trade
    snapshot: MarketSnapshot
    surfaces: dict[str, Any] = field(default_factory=dict)  # contract or symbol -> VolSurface
    history: dict[str, pd.Series] = field(default_factory=dict)  # symbol -> front continuous closes
    artefacts: dict[str, Any] = field(default_factory=dict)  # last results, for the UI

    @classmethod
    def build(cls, trade: Trade, snapshot: MarketSnapshot | None = None) -> LabSession:
        if snapshot is None:
            from energylab.data.snapshot import market_snapshot

            snapshot = market_snapshot(trade.symbols)
        missing = [c for c in trade.contracts if c not in snapshot.forwards]
        if missing:
            raise ValueError(f"no forward price for {missing}; available: {sorted(snapshot.forwards)}")
        from energylab.lab import default_surfaces

        return cls(trade=trade, snapshot=snapshot, surfaces=default_surfaces(snapshot))

    def surface(self) -> dict[str, Any] | None:
        return self.surfaces or None

    def front_history(self, symbol: str) -> pd.Series:
        if symbol not in self.history:
            from energylab.contracts import get_product
            from energylab.data import yahoo

            df = yahoo.history(get_product(symbol).yahoo_continuous)
            self.history[symbol] = df["close"].dropna()
        return self.history[symbol]


# ---------------------------------------------------------------- tools


def trade_analytics(s: LabSession) -> str:
    """Leg-by-leg valuation, money greeks and the trade summary (premium, max P&L, breakevens, PoP)."""
    from energylab.analytics import trade_summary, value_trade

    table = value_trade(s.trade, s.snapshot, s.surface())
    summary = trade_summary(s.trade, s.snapshot, s.surface())
    s.artefacts["valuation"], s.artefacts["summary"] = table, summary
    return to_json({"trade": s.trade.describe(), "asof": s.snapshot.asof, "legs": table,
                    "summary": summary, "market_notes": s.snapshot.notes})


def evaluate_variant(s: LabSession, trade_json: str) -> str:
    """Summary of an alternative structure (same market), to compare against the original."""
    from energylab.analytics import trade_summary

    variant = Trade.model_validate_json(trade_json)
    missing = [c for c in variant.contracts if c not in s.snapshot.forwards]
    if missing:
        return to_json({"error": f"no forward for {missing}", "available": sorted(s.snapshot.forwards)})
    return to_json({"variant": variant.describe(), "summary": trade_summary(variant, s.snapshot, s.surface())})


def scenarios(s: LabSession, vol_shift_points: float = 0.0, days_forward: int = 0) -> str:
    """P&L grid over relative futures moves (-30%..+30%) for a vol shift (in vol points) and a time roll."""
    from energylab.analytics import scenario_grid

    shifts = np.round(np.linspace(-0.3, 0.3, 13), 3)
    vols = sorted({0.0, vol_shift_points / 100.0})
    days = sorted({0, int(days_forward)})
    g = scenario_grid(s.trade, s.snapshot, s.surface(), spot_shifts=shifts, vol_shifts=vols, days_forward=days)
    s.artefacts["scenarios"] = g
    pivot = g.pivot_table(index="spot_shift", columns=["vol_shift", "days"], values="pnl")
    pivot.columns = [f"vol{v * 100:+.0f}pt_d{d}" for v, d in pivot.columns]
    return to_json({"pnl_usd_by_spot_shift": pivot.reset_index().to_dict(orient="records")})


def vol_surface(s: LabSession, contract: str | None = None) -> str:
    """Smile and skew metrics (ATM, 25d/10d risk reversal and butterfly) for a contract of the trade."""
    from energylab.contracts import year_fraction
    from energylab.instruments import Leg
    from energylab.volsurface import FlatSurface, skew_metrics, smile_table

    contract = (contract or s.trade.legs[0].contract).upper()
    F = s.snapshot.forwards.get(contract)
    if F is None:
        return to_json({"error": f"unknown contract {contract}"})
    probe = Leg(kind="call", contract=contract, quantity=1, strike=F)
    T = max(year_fraction(s.snapshot.asof, probe.expiry), 1 / 365)
    surf = (s.surfaces.get(contract) or s.surfaces.get(probe.symbol)
            or FlatSurface(s.snapshot.atm_vols.get(contract, float("nan"))))
    smile = smile_table(surf, F, T, n=11, width=0.3)
    out = {"contract": contract, "forward": F, "T_years": T, "surface": surf.describe(),
           "skew": skew_metrics(surf, F, T), "smile": smile}
    s.artefacts[f"smile_{contract}"] = smile
    return to_json(out)


def market_context(s: LabSession, symbol: str | None = None) -> str:
    """Forward curve shape, recent returns, realized vol, COT positioning for a product."""
    symbol = (symbol or s.trade.symbols[0]).upper()
    out: dict[str, Any] = {"symbol": symbol}
    curve = {c: p for c, p in s.snapshot.forwards.items() if c.startswith(symbol) and len(c) == len(symbol) + 3}
    out["curve"] = curve
    if len(curve) >= 2:
        vals = list(curve.values())
        out["curve_shape"] = "backwardation" if vals[0] > vals[-1] else "contango"
        out["m1_minus_last"] = vals[0] - vals[-1]
    try:
        px = s.front_history(symbol)
        r = np.log(px).diff().dropna()
        out["last_close"] = float(px.iloc[-1])
        out["returns"] = {f"{n}d": float(px.iloc[-1] / px.iloc[-1 - n] - 1) for n in (1, 5, 21, 63) if len(px) > n}
        out["realized_vol"] = {f"{n}d": float(r.tail(n).std() * np.sqrt(252)) for n in (10, 22, 66, 252)}
        out["1y_range"] = [float(px.tail(252).min()), float(px.tail(252).max())]
    except Exception as e:  # network / cache failure must not kill the analysis
        out["history_error"] = str(e)
    try:
        from energylab.data import cftc

        cot = cftc.cot(symbol, years=2)
        if len(cot):
            last = cot.iloc[-1]
            col = "mm_net" if "mm_net" in cot else cot.columns[-1]
            out["cot"] = {"date": cot.index[-1], "managed_money_net": float(last[col]),
                          "mm_net_1y_pct_rank": float((cot[col].tail(52) <= last[col]).mean()),
                          "mm_net_change_4w": float(last[col] - cot[col].iloc[-5]) if len(cot) > 5 else None}
    except Exception as e:
        out["cot_error"] = str(e)
    return to_json(out)


def backtest(s: LabSession, years: int = 10, hold_days: int = 0, iv_rv_ratio: float = 1.10,
             entry_every: str = "M") -> str:
    """Model-priced historical replay of the structure (monthly entries) on the front-month series."""
    from energylab.backtest import RealizedVolModel, StructureTemplate, backtest_structure

    symbol = s.trade.legs[0].symbol
    px = s.front_history(symbol)
    start = px.index[-1] - pd.DateOffset(years=years)
    template = StructureTemplate.from_trade(s.trade, s.snapshot)
    res = backtest_structure(template, px, RealizedVolModel(px, iv_rv_ratio=iv_rv_ratio),
                             entry_every=entry_every, hold_days=hold_days or None, start=start)
    s.artefacts["backtest"] = res
    trades = res.trades
    by_year = (trades.assign(year=pd.to_datetime(trades["entry_date"]).dt.year).groupby("year")["pnl"].sum()
               if len(trades) else pd.Series(dtype=float))
    return to_json({"template": str(template), "stats": res.stats, "assumptions": res.assumptions,
                    "pnl_by_entry_year": by_year.to_dict(), "worst_trades": trades.nsmallest(5, "pnl") if len(trades) else [],
                    "best_trades": trades.nlargest(3, "pnl") if len(trades) else []})


def monitor_flags(s: LabSession) -> str:
    """Current statistical flags on cracks and spreads (z-scores, seasonality, vol regime, outliers)."""
    from energylab.lab import spread_frame
    from energylab.monitor import scan

    spreads = spread_frame()
    flags = scan(spreads)
    latest = spreads.dropna(how="all").iloc[-1].to_dict() if len(spreads) else {}
    return to_json({"latest_spreads": latest, "flags": [f.__dict__ for f in flags][-40:]})


def news(s: LabSession, query: str | None = None, days: int = 7) -> str:
    """Recent energy news headlines for a query (defaults to the trade's products)."""
    from energylab.contracts import get_product
    from energylab.data import news as news_src

    query = query or " OR ".join(get_product(x).name.split(" (")[0] for x in s.trade.symbols)
    df = news_src.fetch(query, days=days, max_items=25)
    s.artefacts["news"] = df
    return to_json({"query": query, "items": df[["published", "source", "title", "url"]].head(25) if len(df) else []})


TOOLS = {
    "trade_analytics": trade_analytics,
    "evaluate_variant": evaluate_variant,
    "scenarios": scenarios,
    "vol_surface": vol_surface,
    "market_context": market_context,
    "backtest": backtest,
    "monitor_flags": monitor_flags,
    "news": news,
}


def safe_call(fn, *args, **kwargs) -> str:
    """Run a tool, turning exceptions into a JSON error the model can read and recover from."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        log.exception("tool %s failed", getattr(fn, "__name__", fn))
        return to_json({"error": f"{type(e).__name__}: {e}"})
