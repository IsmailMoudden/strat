"""Desk tools shared by the analyst agents and the chat: they read the platform the way a trader sees it.

Each tool is a plain function of a `DeskContext` returning a compact JSON string for the model. Tools that
produce something worth showing (a payoff, an equity curve, a table, a price chart) also append a display
block to ``ctx.blocks``; the chat streams those to the UI and the desk attaches them to the brief.

The tools call the API layer's cached builders (`energylab.api.server`), so an agent reads exactly the numbers
on the screens (Monitor, Curves, Models, Edge) and shares their cache with the UI.
"""
from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from energylab.ai.tools import to_json

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


@dataclass
class DeskContext:
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    agent: str = "chat"
    blocks: list[dict] = field(default_factory=list)
    on_block: Callable[[dict], None] | None = None
    calls: list[dict] = field(default_factory=list)

    def show(self, kind: str, title: str, data: dict) -> str:
        block = {"id": uuid.uuid4().hex[:8], "kind": kind, "title": title, "data": data}
        self.blocks.append(block)
        if self.on_block:
            self.on_block(block)
        return block["id"]


def _srv():
    from energylab.api import server

    return server


def safe(fn: Callable[..., str], *args, **kwargs) -> str:
    try:
        return fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001 - the model reads the error and recovers
        log.exception("desk tool %s failed", getattr(fn, "__name__", fn))
        return to_json({"error": f"{type(e).__name__}: {e}"})


# ---------------------------------------------------------------- reading the platform


def market_overview(ctx: DeskContext) -> str:
    """Front prices and daily moves for every product, plus curve shape and calendar spreads."""
    s = _srv()
    m = s.market()
    curves = {r["symbol"]: r for r in s.monitor_curve()["products"]}
    rows = []
    for p in m["products"]:
        f = p.get("front") or {}
        c = curves.get(p["symbol"], {})
        rows.append({"symbol": p["symbol"], "name": p["name"], "unit": p["unit"], "last": f.get("last"),
                     "chg": f.get("change"), "chg_pct": f.get("change_pct"), "date": f.get("date"),
                     "shape": c.get("shape"), "m1m2": (c.get("m1m2") or {}).get("value"),
                     "m1m6": (c.get("m1m6") or {}).get("value"), "m1m12": (c.get("m1m12") or {}).get("value"),
                     "front_atm_vol": next((r["atm_vol"] for r in p["contracts"] if r.get("atm_vol")), None)})
    return to_json({"asof": m["asof"], "source": m["source"], "notes": m["notes"], "products": rows})


def forward_curve(ctx: DeskContext, symbol: str) -> str:
    """Listed futures curve of one product (contract, forward, ATM vol, expiries)."""
    s = _srv()
    sym = symbol.upper()
    prod = next((p for p in s.market()["products"] if p["symbol"] == sym), None)
    if prod is None:
        return to_json({"error": f"unknown symbol {symbol}"})
    rows = [{k: r[k] for k in ("contract", "forward", "atm_vol", "option_expiry")} for r in prod["contracts"]]
    return to_json({"symbol": sym, "unit": prod["unit"], "curve": rows[:24]})


def spread_monitor(ctx: DeskContext) -> str:
    """Cracks, regional and calendar spreads: level, 1y and seasonal z-scores, percentile, realized vol and the
    statistical flags. Descriptive: the walk-forward audit found that stretched spreads do not revert on average."""
    m = _srv().monitor()
    rows = [{"name": r["name"], "label": r["label"], "unit": r["unit"], "group": r["group"], "last": r["last"],
             "chg_1d": r["chg_1d"], "chg_5d": r["chg_5d"], "z_1y": r["z_1y"], "z_seasonal": r["z_seasonal"],
             "pct_1y": r["pct_1y"], "rv_20": r["rv_20"], "roll_today": r["roll_today"]} for r in m["spreads"]]
    flags = [f for f in m["flags"] if f["severity"] != "info"][:25]
    return to_json({"spreads": rows, "flags": flags})


def vol_watch(ctx: DeskContext) -> str:
    """Realized vol by product (20d/60d, 3y percentile, HAR 5-day forecast) and, for WTI, the debiased OVX
    forecast of next-month realized vol (the lab's validated vol model: OOS R² +26% over HAR)."""
    rows = []
    for r in _srv().monitor_vol()["products"]:
        rows.append({k: r.get(k) for k in ("symbol", "last", "rv_20", "rv_60", "rv_pct", "rv_med_3y", "har_5d")}
                    | ({"ovx": {k: r["ovx"].get(k) for k in ("ovx", "forecast_21d", "har_21d", "date")}}
                       if r.get("ovx") else {}))
    return to_json({"products": rows, "note": "OVX minus forecast = variance premium priced in USO options, "
                                              "vol points. Vol in decimals."})


def edge_board(ctx: DeskContext) -> str:
    """The Edge screen: carry, momentum, seasonality and spread signals per market with costs and Holm-corrected
    significance, as the platform computes them."""
    e = _srv().edge_view()
    keep = ("instrument", "kind", "label", "signal_text", "side", "strength", "sharpe", "sharpe_gross", "sharpe_3y",
            "sharpe_h1", "sharpe_h2", "t_stat", "p_adj", "significant", "score")
    rows = [{k: r[k] for k in keep if k in r} for r in e.get("rows", [])[:30]]
    return to_json({"rows": rows, "target_vol": e.get("target_vol"), "costs": e.get("costs")})


def product_models(ctx: DeskContext, symbol: str) -> str:
    """Distribution and dynamics fits for a product (GARCH, t, Merton jumps, curve model)."""
    d = _srv().models_view(symbol)
    keep = {k: d[k] for k in d if k not in ("returns", "hist", "series", "paths")}
    return to_json(keep, max_chars=9000)


def cot_positioning(ctx: DeskContext, symbol: str) -> str:
    """CFTC managed-money net position, its 1y rank and 4-week change."""
    from energylab.data import cftc

    cot = cftc.cot(symbol.upper(), years=3)
    if not len(cot):
        return to_json({"error": "no COT data"})
    col = "mm_net" if "mm_net" in cot else cot.columns[-1]
    last = cot[col].iloc[-1]
    return to_json({"symbol": symbol.upper(), "date": cot.index[-1], "managed_money_net": last,
                    "rank_1y": float((cot[col].tail(52) <= last).mean()),
                    "chg_4w": float(last - cot[col].iloc[-5]) if len(cot) > 5 else None,
                    "last_12_weeks": cot[col].tail(12)})


def news_headlines(ctx: DeskContext, query: str = "crude oil OR OPEC OR refinery OR diesel", days: int = 3) -> str:
    """Recent headlines from the lab's news feed (Google News RSS)."""
    from energylab.data import news as news_mod

    df = news_mod.fetch(query, days=days, max_items=30)
    items = df[["published", "source", "title", "url"]].head(30) if len(df) else []
    return to_json({"query": query, "items": items})


def lab_research(ctx: DeskContext) -> str:
    """The lab's validated and rejected research results (what holds out of sample, what does not)."""
    path = ROOT / "docs" / "research_agents" / "05_resultats.md"
    text = path.read_text() if path.exists() else "no research notes found"
    return text[:14000]


# ---------------------------------------------------------------- doing things


def price_structure(ctx: DeskContext, structure_json: str, show: bool = True) -> str:
    """Value an option/futures structure on today's market and show its payoff chart."""
    from energylab.analytics import payoff_profile, trade_summary, value_trade
    from energylab.instruments import Trade

    s = _srv()
    trade = Trade.model_validate_json(structure_json)
    snap, surf = s._snapshot(), s._surfaces()
    missing = sorted({leg.contract for leg in trade.legs} - set(snap.forwards))
    if missing:
        return to_json({"error": f"no forward for {missing}", "available": sorted(snap.forwards)[:60]})
    summary = trade_summary(trade, snap, surf)
    table = value_trade(trade, snap, surf)
    block = None
    if show:
        payoff, _ = payoff_profile(trade, snap, surf, summary, n=121)
        block = ctx.show("payoff", trade.name, {"payoff": payoff, "summary": _summary_view(summary),
                                               "legs": json.loads(trade.model_dump_json())["legs"]})
    return to_json({"structure": trade.describe(), "summary": summary, "legs": table, "chart_id": block,
                    "asof": snap.asof})


def _summary_view(summary: dict) -> dict:
    keys = ("net_premium", "max_profit", "max_loss", "unbounded_upside", "unbounded_downside", "breakevens",
            "probability_of_profit", "pnl_basis")
    out = {k: summary.get(k) for k in keys if k in summary}
    out["greeks"] = {k: v for k, v in (summary.get("greeks") or {}).items() if k != "delta"}
    return out


def test_signal(ctx: DeskContext, spec_json: str, show: bool = True) -> str:
    """Backtest a rule from the fixed menu (see SignalSpec) with roll-clean data, costs and Holm correction."""
    from energylab.agents.signals import SignalSpec
    from energylab.agents.signals import test_signal as run

    spec = SignalSpec.model_validate_json(spec_json)
    res = run(spec, run_id=ctx.run_id, agent=ctx.agent)
    if show:
        title = f"{spec.series} {spec.rule} · {res['verdict']}"
        res["chart_id"] = ctx.show("equity", title, {"equity": res["equity"], "stats": res["stats"],
                                                     "verdict": res["verdict"], "p_holm": res["p_holm"],
                                                     "spec": res["spec"]})
    res = {k: v for k, v in res.items() if k != "equity"}
    return to_json(res)


def show_history(ctx: DeskContext, series: str, years: int = 3) -> str:
    """Chart a product's front price (CL, BZ, HO, RB, NG, TTF) or a Monitor spread over `years`."""
    s = _srv()
    years = max(1, min(int(years), 20))
    name = series.strip()
    if name.upper() in s.PRODUCTS:
        df = s._front(name.upper())["close"].dropna()
        unit = s.PRODUCTS[name.upper()].unit
        label = s.PRODUCTS[name.upper()].name
    else:
        sp = s._spreads()
        if name not in sp:
            return to_json({"error": f"unknown series {series}", "spreads": list(sp.columns)})
        df = sp[name].dropna()
        meta = s._meta(name)
        unit, label = meta["unit"], meta["label"]
    df = df[df.index >= df.index[-1] - pd.DateOffset(years=years)]
    pts = df if len(df) <= 800 else df.resample("W").last().dropna()
    cid = ctx.show("timeseries", f"{label} ({unit})", {
        "series": [{"name": label, "t": [d.strftime("%Y-%m-%d") for d in pts.index],
                    "v": [round(float(v), 4) for v in pts]}], "unit": unit})
    return to_json({"series": name, "last": float(df.iloc[-1]), "min": float(df.min()), "max": float(df.max()),
                    "change": float(df.iloc[-1] - df.iloc[0]), "chart_id": cid})


def show_table(ctx: DeskContext, title: str, columns: list[str], rows: list[list[Any]]) -> str:
    """Display a table to the user (comparisons, signal lists, scenario summaries)."""
    cid = ctx.show("table", title, {"columns": columns[:12], "rows": [r[:12] for r in rows[:60]]})
    return to_json({"chart_id": cid, "rows": len(rows)})


def latest_briefs(ctx: DeskContext) -> str:
    """The latest desk run: each analyst agent's headline, signals and strategies, and the desk summary."""
    from energylab.agents.desk import latest_run

    run = latest_run()
    if run is None:
        return to_json({"error": "no desk run yet"})
    slim = {"run_id": run.get("run_id"), "started": run.get("started"), "summary": run.get("summary"),
            "briefs": [{k: b.get(k) for k in ("agent", "headline", "stance", "signals", "strategies", "debrief")}
                       for b in run.get("briefs", [])]}
    return to_json(slim, max_chars=14000)
