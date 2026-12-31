"""Constrained signal tester for the desk agents: they pick from a fixed menu of rules, never write code.

Guardrails live here, not in prompts:

* Series are roll-clean: outrights use `energylab.rolled` (returns of the contract actually held, roll days
  excluded); spreads use the Monitor definitions back-adjusted with `edge.roll_adjust` (roll-day changes zeroed).
* Positions are decided on the close of day t and earn day t+1: no look-ahead.
* Costs are charged on every change of position (default: about one tick plus slippage per leg).
* Rules have fixed parameters (nothing is fitted), but an agent can try many parameter sets: every test is
  written to a trial registry, and the p-value it gets back is Holm-corrected over all trials of the same run,
  so trying twenty variants does not produce a "significant" one by luck.
* Verdict: ``survives`` needs a Holm p < 0.05, a positive net Sharpe in both halves of the sample and in the
  last three years; ``weak`` is a positive net Sharpe without that; otherwise ``reject``.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from energylab import evaluation as ev
from energylab.data.store import home

DAYS = 252
OUTRIGHTS = ("CL", "BZ", "HO", "RB", "NG")
OUTRIGHT_COST_BPS = 3.0          # per unit of turnover, round trip half: ~1 tick + slippage on CL at $70
SPREAD_COST_PER_LEG = 0.03       # USD/bbl (or USD/MMBtu for gas spreads) per leg per unit of turnover
_lock = threading.Lock()


class SignalSpec(BaseModel):
    """What an agent may test. Every field is bounded so the search space stays small and auditable."""

    series: str = Field(description="Outright CL, BZ, HO, RB, NG, or a Monitor spread name such as crack_321, "
                                    "ho_crack, rb_crack, ho_rb, brent_wti, ho_brent, rb_brent, crack_211")
    rule: Literal["momentum", "trend_ma", "reversion", "seasonal", "carry"] = Field(
        description="momentum: sign of the change over `lookback` days. trend_ma: sign of price minus its "
                    "`lookback`-day average. reversion: fade a rolling z-score over `window` days beyond "
                    "`z_entry`, exit inside `z_exit`. seasonal: hold `side` during `months`. carry (outrights "
                    "CL, HO, RB only): long when the curve is backwardated (c1 > c2), short in contango.")
    lookback: int = Field(20, ge=2, le=260)
    window: int = Field(252, ge=40, le=756)
    z_entry: float = Field(2.0, ge=0.5, le=4.0)
    z_exit: float = Field(0.5, ge=0.0, le=2.0)
    months: list[int] = Field(default_factory=list, description="Calendar months 1-12 for the seasonal rule")
    side: Literal["long", "short"] = "long"
    long_only: bool = False
    start: str = Field("2010-01-01", description="First date of the test, ISO")
    cost_multiplier: float = Field(1.0, ge=0.5, le=5.0, description="Scale the default costs")


@dataclass
class Prepared:
    level: pd.Series        # level the rule looks at (back-adjusted)
    pnl_unit: pd.Series     # P&L of one unit held from t-1 to t (return for outrights, $ change for spreads)
    unit_cost: float        # cost per unit of turnover, same units as pnl_unit
    legs: int
    kind: str               # outright | spread
    carry: pd.Series | None = None


def _prepare(spec: SignalSpec) -> Prepared:
    name = spec.series.strip()
    if name.upper() in OUTRIGHTS:
        from energylab.rolled import rolled

        df = rolled(name.upper())
        carry = None
        if "c2" in df and df["c2"].notna().any():
            carry = np.sign(df["c1"] - df["c2"]).where(df["c2"].notna())
        return Prepared(level=np.log(df["index_level"]), pnl_unit=df["ret"].fillna(0.0),
                        unit_cost=OUTRIGHT_COST_BPS * 1e-4 * spec.cost_multiplier, legs=1, kind="outright",
                        carry=carry)
    from energylab.edge import roll_adjust
    from energylab.lab import front_prices
    from energylab.monitor import spreads

    if name not in spreads.SPREADS:
        raise ValueError(f"unknown series {name!r}; outrights {OUTRIGHTS} or spreads {sorted(spreads.SPREADS)}")
    legs = list(spreads.SPREADS[name].legs)
    px = front_prices(start="2007-01-01")
    s = spreads.compute(px)[name].dropna()
    adj = roll_adjust(s, legs)
    return Prepared(level=adj, pnl_unit=adj.diff().fillna(0.0),
                    unit_cost=SPREAD_COST_PER_LEG * len(legs) * spec.cost_multiplier, legs=len(legs),
                    kind="spread")


def _positions(spec: SignalSpec, p: Prepared) -> pd.Series:
    x = p.level
    if spec.rule == "momentum":
        pos = np.sign(x - x.shift(spec.lookback))
    elif spec.rule == "trend_ma":
        pos = np.sign(x - x.rolling(spec.lookback, min_periods=spec.lookback).mean())
    elif spec.rule == "reversion":
        mu = x.rolling(spec.window, min_periods=int(spec.window * 0.8)).mean()
        sd = x.rolling(spec.window, min_periods=int(spec.window * 0.8)).std()
        z = ((x - mu) / sd).to_numpy()
        out = np.zeros(len(z))
        cur = 0.0
        for i, zi in enumerate(z):
            if not np.isfinite(zi):
                cur = 0.0
            elif cur == 0.0 and abs(zi) >= spec.z_entry:
                cur = -np.sign(zi)
            elif cur != 0.0 and abs(zi) <= spec.z_exit:
                cur = 0.0
            out[i] = cur
        pos = pd.Series(out, index=x.index)
    elif spec.rule == "seasonal":
        if not spec.months:
            raise ValueError("seasonal rule needs months")
        sign = 1.0 if spec.side == "long" else -1.0
        pos = pd.Series(np.where(x.index.month.isin(spec.months), sign, 0.0), index=x.index)
    elif spec.rule == "carry":
        if p.carry is None or p.carry.notna().sum() < 500:
            raise ValueError("carry needs c1 and c2: only CL, HO, RB (EIA period to 2024-04)")
        pos = p.carry.reindex(x.index)
    else:  # pragma: no cover
        raise ValueError(spec.rule)
    pos = pd.Series(pos, index=x.index).fillna(0.0)
    if spec.long_only:
        pos = pos.clip(lower=0.0)
    return pos


def _registry() -> Path:
    path = home() / "agents" / "trials.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def run_trials(run_id: str) -> list[dict]:
    path = _registry()
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("run_id") == run_id:
            out.append(row)
    return out


def test_signal(spec: SignalSpec, run_id: str = "adhoc", agent: str = "user") -> dict:
    """Backtest one rule, register the trial, and return stats, a Holm-corrected p-value and a verdict."""
    p = _prepare(spec)
    pos = _positions(spec, p)
    start = pd.Timestamp(spec.start)
    held = pos.shift(1).fillna(0.0)                              # decided at t-1 close, earns day t
    gross = held * p.pnl_unit
    cost = pos.diff().abs().fillna(pos.abs()).shift(1).fillna(0.0) * p.unit_cost
    net = (gross - cost)[lambda s: s.index >= start]
    gross = gross[gross.index >= start]
    if len(net) < 500 or (held[held.index >= start] != 0).sum() < 60:
        raise ValueError("too little data or too few days in a position to judge (need 500 days, 60 active)")
    test = ev.mean_test(net.to_numpy(), lags=10)
    recent = net[net.index >= net.index[-1] - pd.DateOffset(years=3)]
    eq = net.cumsum()
    dd = float((eq - eq.cummax()).min())
    vol = float(net.std() * math.sqrt(DAYS))
    active = held[held.index >= start] != 0
    trades = int((pos[pos.index >= start].diff().abs() > 0).sum())
    stats = {
        "sharpe_net": ev.sharpe(net, DAYS), "sharpe_gross": ev.sharpe(gross, DAYS),
        "sharpe_first_half": _sh(net.iloc[: len(net) // 2]),
        "sharpe_second_half": _sh(net.iloc[len(net) // 2:]),
        "split_date": net.index[len(net) // 2].date().isoformat(),
        "sharpe_last_3y": ev.sharpe(recent, DAYS),
        "t_stat_hac": test.get("t"), "p_value": test.get("p"),
        "ann_return": float(net.mean() * DAYS), "ann_vol": vol, "max_drawdown": dd,
        "max_dd_in_vols": dd / vol if vol else None,
        "time_in_market": float(active.mean()), "trades": trades,
        "years": round(len(net) / DAYS, 1), "first": net.index[0].date().isoformat(),
        "last": net.index[-1].date().isoformat(),
        "units": "daily return of 1x notional" if p.kind == "outright" else "USD per unit of spread per day",
        "current_position": float(pos.iloc[-1]),
    }
    with _lock:
        prior = run_trials(run_id)
        pvals = [r["p_value"] for r in prior if r.get("p_value") is not None] + [stats["p_value"] or 1.0]
        p_holm = ev.holm(pvals)[-1]
        row = {"ts": dt.datetime.now().isoformat(timespec="seconds"), "run_id": run_id, "agent": agent,
               "spec": spec.model_dump(), "p_value": stats["p_value"], "sharpe_net": stats["sharpe_net"]}
        with _registry().open("a") as f:
            f.write(json.dumps(row, default=str) + "\n")
    positive = all((v or 0) > 0 for v in (stats["sharpe_first_half"], stats["sharpe_second_half"], stats["sharpe_last_3y"]))
    verdict = ("survives" if p_holm < 0.05 and positive and (stats["sharpe_net"] or 0) > 0
               else "weak" if (stats["sharpe_net"] or 0) > 0 else "reject")
    weekly = eq.resample("W").last().dropna()
    return {
        "spec": spec.model_dump(), "stats": _round(stats), "p_holm": round(float(p_holm), 4),
        "trials_in_run": len(pvals), "verdict": verdict,
        "equity": {"dates": [d.date().isoformat() for d in weekly.index], "values": [round(float(v), 6) for v in weekly]},
        "notes": "Roll-clean series, positions lagged one day, costs on every position change. "
                 "Holm correction over every test of this run.",
    }


def _sh(x: pd.Series) -> float | None:
    return ev.sharpe(x, DAYS) if len(x) > 120 else None


def _round(d: dict) -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, float):
            out[k] = None if not math.isfinite(v) else round(v, 4)
        elif isinstance(v, dict):
            out[k] = _round(v)
        else:
            out[k] = v
    return out
