"""Test 1: is selling oil variance worth it once you only sell in some regimes?

Proxy trade: on each day t, sell a 21-trading-day variance swap on front WTI at strike K = OVX_t - COST_VOL
(OVX is the 30-day implied vol of USO options; the haircut stands for the bid-ask of selling vol). P&L per unit
of vega notional, in vol points: (K² - RV²) / (2K), RV = realized vol of the roll-clean front CL position over
t+1..t+21 (energylab.rolled). A "capped" variant limits RV to 2.5 x K, the usual cap of a capped variance swap;
capped swaps strike below uncapped ones, so the capped numbers are optimistic.

Rules are fixed in advance (no parameter search) and compared after a Holm correction:
  always          sell every day
  iv_gt_rv        OVX above trailing 21d realized vol
  rv_falling      OVX above trailing 10d RV and 10d RV below 21d RV (realized vol coming down)
  high_falling    OVX above its trailing 1y median and below its level 5 days earlier
  high_falling_iv high_falling and iv_gt_rv
Daily entries overlap (21-day holding): t-stats use Newey-West with 20 lags; Sharpe and worst month use
non-overlapping monthly entries (every 21st day, averaged over the 21 possible start offsets for the Sharpe).

Run: python -m research.vrp_conditional   (writes research/results/vrp_conditional.json)
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from energylab import evaluation as ev
from energylab.data import fred
from energylab.rolled import forward_realized_vol, realized_vol, rolled

H = 21
COST_VOL = 0.5     # vol points given up when selling
CAP = 2.5
OUT = Path(__file__).resolve().parent / "results" / "vrp_conditional.json"
PERIODS = [("2007-05", "2014-06"), ("2014-07", "2020-12"), ("2021-01", "2026-12")]


def build() -> pd.DataFrame:
    cl = rolled("CL")
    ovx = fred.series("OVXCLS", start="2007-01-01").rename("ovx")
    df = cl[["ret"]].join(ovx, how="inner")  # OVX dates that are CL trading days
    df["rv21"] = realized_vol(df["ret"], 21) * 100
    df["rv10"] = realized_vol(df["ret"], 10) * 100
    df["rv_fwd"] = forward_realized_vol(df["ret"], H) * 100
    df["ovx_med1y"] = df["ovx"].rolling(252, min_periods=200).median()
    df["ovx_5d"] = df["ovx"].shift(5)
    k = df["ovx"] - COST_VOL
    df["pnl"] = (k**2 - df["rv_fwd"] ** 2) / (2 * k)
    rv_cap = np.minimum(df["rv_fwd"], CAP * k)
    df["pnl_capped"] = (k**2 - rv_cap**2) / (2 * k)
    df["spread"] = df["ovx"] - df["rv_fwd"]
    return df


def rules(df: pd.DataFrame) -> dict[str, pd.Series]:
    iv_gt_rv = df["ovx"] > df["rv21"]
    high_falling = (df["ovx"] > df["ovx_med1y"]) & (df["ovx"] < df["ovx_5d"])
    return {
        "always": pd.Series(True, index=df.index),
        "iv_gt_rv": iv_gt_rv,
        "rv_falling": (df["ovx"] > df["rv10"]) & (df["rv10"] < df["rv21"]),
        "high_falling": high_falling,
        "high_falling_iv": high_falling & iv_gt_rv,
    }


def monthly(pnl: pd.Series, offset: int = 0) -> pd.Series:
    """Non-overlapping entries: every H-th row from ``offset``; inactive days count as 0 (flat)."""
    return pnl.fillna(0.0).iloc[offset::H]


def evaluate(df: pd.DataFrame, col: str) -> dict:
    out = {}
    valid = df[col].notna()
    for name, on in rules(df).items():
        active = on.fillna(False) & valid
        pnl = df[col].where(active, 0.0).where(valid)
        traded = df.loc[active, col]
        sharpes = [ev.sharpe(monthly(pnl, o), 12) for o in range(H)]
        m0 = monthly(pnl)
        row = {
            "share_days_active": round(float(active.sum() / valid.sum()), 3),
            "per_trade": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in ev.mean_test(traded, H - 1).items()},
            "per_day_incl_flat": ev.mean_test(pnl, H - 1),
            "sharpe_monthly": round(float(np.nanmean(sharpes)), 3),
            "worst_month": round(float(m0.min()), 2),
            "worst_5": [round(float(x), 1) for x in m0.nsmallest(5)],
            "periods": {f"{a}..{b}": round(float(traded.loc[a:b].mean()), 2) if len(traded.loc[a:b]) else None
                        for a, b in PERIODS},
            "halves": {k: round(v["mean"], 3) for k, v in ev.halves(traded, H - 1).items() if isinstance(v, dict)},
        }
        out[name] = row
    p = [out[n]["per_day_incl_flat"]["p"] for n in out]
    for n, padj in zip(out, ev.holm(p), strict=True):
        out[n]["holm_p"] = round(padj, 4)
        out[n]["per_day_incl_flat"] = {k: (round(v, 4) if isinstance(v, float) else v)
                                       for k, v in out[n]["per_day_incl_flat"].items()}
    return out


def main() -> dict:
    df = build()
    s = df["spread"].dropna()
    res = {
        "sample": [str(s.index[0].date()), str(s.index[-1].date())],
        "spread_ovx_minus_fwd_rv": {"median": round(float(s.median()), 2), "mean": round(float(s.mean()), 2),
                                    "share_positive": round(float((s > 0).mean()), 3),
                                    "t_hac": round(ev.mean_test(s, H - 1)["t"], 2)},
        "uncapped": evaluate(df, "pnl"),
        "capped_2.5x": evaluate(df, "pnl_capped"),
        "notes": "vol points per unit vega notional per 21-day swap; OVX is USO 30d implied, RV from roll-clean "
                 "front CL (EIA settlements to 2024-04, Yahoo after with roll days dropped); cost 0.5 vol pt.",
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2, default=lambda x: None if isinstance(x, float) and math.isnan(x) else x))
    return res


if __name__ == "__main__":
    r = main()
    print(json.dumps({k: r[k] for k in ("sample", "spread_ovx_minus_fwd_rv")}, indent=1))
    for variant in ("uncapped", "capped_2.5x"):
        print(f"\n== {variant}")
        for name, row in r[variant].items():
            pt = row["per_trade"]
            print(f"{name:16s} active {row['share_days_active']:.2f}  mean {pt['mean']:+6.2f} med {pt['median']:+6.2f} "
                  f"t {pt['t']:+5.2f}  holm {row['holm_p']:.3f}  SR {row['sharpe_monthly']:+.2f}  "
                  f"worst {row['worst_month']:+7.1f}  periods {row['periods']}  halves {row['halves']}")
