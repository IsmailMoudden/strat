"""Rule-based flags on the latest observation of each spread, with human-readable messages.

Flags describe how unusual the current state is. They are not trade signals. Inputs built from continuous
front-month series can show large moves that are only contract rolls.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import pandas as pd

from energylab.monitor import stats
from energylab.monitor.spreads import SPREADS

DEFAULT_CONFIG: dict[str, float] = {
    "z_window": 252,
    "z_warn": 2.0,
    "z_alert": 3.0,
    "seasonal_years": 5,
    "seasonal_halfwidth_days": 14,
    "seasonal_z": 2.0,
    "pct_window": 252,
    "pct_high": 95.0,
    "pct_low": 5.0,
    "vol_window": 20,
    "vol_median_window": 252,
    "vol_ratio": 1.5,
    "move_window": 252,
    "move_sigma": 4.0,
    "mr_window": 252,
    "half_life_max": 30.0,
    "adf_pvalue": 0.05,
}

_SEVERITY_ORDER = {"alert": 0, "warn": 1, "info": 2}


@dataclass(frozen=True)
class Flag:
    """One observation about a series: ``severity`` is ``info``, ``warn`` or ``alert``."""

    name: str
    severity: str
    metric: str
    value: float
    message: str
    date: dt.date


def _side(v: float) -> str:
    return "above" if v > 0 else "below"


def _scan_one(name: str, s: pd.Series, c: dict[str, float], skip=None, level: pd.Series | None = None) -> list[Flag]:
    spread = SPREADS.get(name)
    label, unit = (spread.label, spread.unit) if spread else (name, "")
    date = s.index[-1].date()
    last = float((level.dropna() if level is not None and level.notna().any() else s).iloc[-1])
    now = f"{label} at {last:.2f}{' ' + unit if unit else ''} on {date.isoformat()}"
    found: list[Flag] = []

    def add(severity: str, metric: str, value: float, detail: str) -> None:
        found.append(Flag(name, severity, metric, float(value), f"{now}: {detail}", date))

    lv = level.dropna() if level is not None else s
    if level is not None and len(lv) and len(s):
        # comparable dates only: scale the observation windows to the share of them
        share = max(len(lv[lv.index >= s.index[-1] - pd.DateOffset(years=3)]) / max(len(s[s.index >= s.index[-1] - pd.DateOffset(years=3)]), 1), 0.2)
    else:
        share = 1.0
    window = max(int(round(c["z_window"] * share)), 20)
    z = stats.rolling_z(lv, window).iloc[-1] if len(lv) else float("nan")
    if abs(z) >= c["z_warn"]:
        severity = "alert" if abs(z) >= c["z_alert"] else "warn"
        add(severity, "rolling_z", z,
            f"{abs(z):.1f} standard deviations {_side(z)} its mean over the last {min(window, len(s))} observations.")

    years = int(c["seasonal_years"])
    sz = stats.seasonal_z(lv, years, int(c["seasonal_halfwidth_days"])).iloc[-1] if len(lv) else float("nan")
    if abs(sz) >= c["seasonal_z"]:
        add("warn", "seasonal_z", sz,
            f"{abs(sz):.1f} standard deviations {_side(sz)} its norm for this time of year "
            f"(up to {years} previous years).")

    window = max(int(round(c["pct_window"] * share)), 20)
    pct = stats.percentile_rank(lv, window).iloc[-1] if len(lv) else float("nan")
    if pct >= c["pct_high"] or pct <= c["pct_low"]:
        add("info", "percentile", pct,
            f"at percentile {pct:.0f} of the last {min(window, len(s))} observations "
            f"({'near the top' if pct >= c['pct_high'] else 'near the bottom'} of the range).")

    vol_window, median_window = int(c["vol_window"]), int(c["vol_median_window"])
    vol = stats.realized_vol(s, vol_window, kind="diff", skip=skip)
    median = vol.rolling(median_window, min_periods=median_window // 2).median().iloc[-1]
    if median > 0 and vol.iloc[-1] > c["vol_ratio"] * median:
        ratio = vol.iloc[-1] / median
        add("warn", "vol_regime", ratio,
            f"{vol_window}-observation realized volatility of daily changes is {ratio:.1f}x its typical "
            "(median) level: volatility regime change.")

    move_window = int(c["move_window"])
    changes = stats.clean_changes(s, skip)
    past = changes.iloc[:-1].tail(move_window).dropna()  # today's move is excluded from its own yardstick
    if skip is not None and s.index[-1] in skip:
        add("info", "roll_day", float(s.diff().iloc[-1]),
            f"roll day: today's change of {s.diff().iloc[-1]:+.2f} includes the switch to the next contract "
            "and is left out of every change-based statistic.")
    elif len(past) >= move_window // 2 and past.std() > 0:
        sigmas = changes.iloc[-1] / past.std()
        if abs(sigmas) > c["move_sigma"]:
            add("alert", "daily_move", sigmas,
                f"moved {changes.iloc[-1]:+.2f} in one observation, {abs(sigmas):.1f} times the usual daily "
                "standard deviation (check for a contract roll or bad print).")

    window = int(c["mr_window"])
    recent = s.tail(window)
    if len(recent) >= window // 2:
        hl = stats.half_life(recent, skip)
        if hl < c["half_life_max"]:
            p = stats.adf(stats.spliced(s, skip).tail(window))["pvalue"]
            if p < c["adf_pvalue"]:
                add("info", "half_life", hl,
                    f"has been mean-reverting over the last {len(recent)} observations (half-life "
                    f"{hl:.1f} observations, ADF p={p:.3f}); past behaviour, not a forecast.")
    return found


def scan(spread_df: pd.DataFrame, config: dict[str, float] | None = None, skip: dict | None = None,
         levels: dict | None = None) -> list[Flag]:
    """Flag the latest available observation of every column of ``spread_df`` (e.g. from
    ``spreads.compute``). ``config`` overrides entries of ``DEFAULT_CONFIG``; unknown keys raise. Results
    are sorted by severity (alerts first). Each flag carries the date of the observation it describes, so
    stale series are visible. ``skip`` maps a column to its roll days, left out of change-based checks;
    ``levels`` maps a column to the series of its comparable levels, used for the level checks."""
    unknown = set(config or {}) - set(DEFAULT_CONFIG)
    if unknown:
        raise KeyError(f"Unknown flag config keys: {sorted(unknown)}")
    c = {**DEFAULT_CONFIG, **(config or {})}
    out: list[Flag] = []
    for name in spread_df.columns:
        s = spread_df[name].replace([np.inf, -np.inf], np.nan).dropna().sort_index()
        if len(s) >= 2:
            out.extend(_scan_one(str(name), s, c, (skip or {}).get(name), (levels or {}).get(name)))
    return sorted(out, key=lambda f: (_SEVERITY_ORDER[f.severity], f.name, f.metric))
