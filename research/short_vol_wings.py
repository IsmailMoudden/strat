"""Test 1b: does short oil vol survive once the tail protection is paid for?

Test 1 found one surviving rule (sell only while realized vol is falling) but only with a free cap on losses.
Here the protection costs premium. Each day t, on the roll-clean front CL path (energylab.rolled):
  straddle   sell a 21-trading-day ATM straddle at OVX_t - 0.5 vol pt, delta-hedge daily with futures
  iron_fly   the same plus long 25-delta put and call bought at OVX_t + w + 0.5 vol pt, w = wing premium
             over ATM in {2, 4, 6} vol pts (typical CL skew puts 25d wings a few points over ATM; it is not
             free data, hence the grid)
Black-76, sticky-strike deltas at each leg's entry vol, hedge cost 2 bp of notional per unit of delta traded.
P&L in % of the futures price at entry. Rules: always, and rv_falling (OVX > 10d RV and 10d RV < 21d RV).
t-stats are Newey-West (20 lags) on daily overlapping entries; Sharpe on monthly non-overlapping entries.

Run: python -m research.short_vol_wings   (writes research/results/short_vol_wings.json)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from energylab import evaluation as ev
from energylab.data import fred
from energylab.rolled import realized_vol, rolled

H = 21
COST_VOL = 0.005
HEDGE_COST = 2e-4
WINGS = (2, 4, 6)
OUT = Path(__file__).resolve().parent / "results" / "short_vol_wings.json"
PERIODS = [("2007-05", "2014-06"), ("2014-07", "2020-12"), ("2021-01", "2026-12")]


def _d1(F, K, T, s):
    sT = s * np.sqrt(T)
    return (np.log(F / K) + 0.5 * sT**2) / sT


def price(F, K, T, s, call: bool):
    d1 = _d1(F, K, T, s)
    d2 = d1 - s * np.sqrt(T)
    if call:
        return F * norm.cdf(d1) - K * norm.cdf(d2)
    return K * norm.cdf(-d2) - F * norm.cdf(-d1)


def delta(F, K, T, s, call: bool):
    d1 = _d1(F, K, T, s)
    return norm.cdf(d1) if call else norm.cdf(d1) - 1.0


def payoff(F, K, call: bool):
    return np.maximum(F - K, 0.0) if call else np.maximum(K - F, 0.0)


def build() -> pd.DataFrame:
    cl = rolled("CL")
    ovx = fred.series("OVXCLS", start="2007-01-01").rename("ovx")
    df = cl[["ret"]].join(ovx, how="inner")
    df["rv21"] = realized_vol(df["ret"], 21) * 100
    df["rv10"] = realized_vol(df["ret"], 10) * 100
    df["level"] = (1.0 + df["ret"].fillna(0.0)).cumprod()
    return df


def simulate(df: pd.DataFrame, wing: float | None) -> pd.Series:
    """P&L (% of entry price) of the delta-hedged short structure entered at each date (NaN if the next
    H days are not all in the data)."""
    lvl = df["level"].to_numpy()
    sig = df["ovx"].to_numpy() / 100
    n = len(df) - H
    F = np.stack([lvl[k:k + n] / lvl[:n] for k in range(H + 1)])  # (H+1, n), F[0] = 1
    T = np.array([(H - k) / 252 for k in range(H + 1)])
    s_atm = sig[:n]
    # legs: (sign, strike, model vol, trade vol, is_call); short = -1
    legs = [(-1, np.ones(n), s_atm, s_atm - COST_VOL, True), (-1, np.ones(n), s_atm, s_atm - COST_VOL, False)]
    if wing is not None:
        sw = s_atm + wing / 100
        kp, kc = strikes_25d(sw, T[0])
        legs += [(+1, kp, sw, sw + COST_VOL, False), (+1, kc, sw, sw + COST_VOL, True)]
    pnl = np.zeros(n)
    for sgn, K, _s_model, s_trade, call in legs:
        pnl += sgn * (payoff(F[H], K, call) - price(1.0, K, T[0], s_trade, call))
    prev = np.zeros(n)
    for k in range(H):
        d = sum(sgn * delta(F[k], K, T[k], s_model, call) for sgn, K, s_model, _, call in legs)
        pnl -= d * (F[k + 1] - F[k])          # hedge: hold -delta futures
        pnl -= HEDGE_COST * np.abs(d - prev) * F[k]
        prev = d
    pnl -= HEDGE_COST * np.abs(prev) * F[H]
    out = pd.Series(np.nan, index=df.index)
    out.iloc[:n] = pnl * 100
    return out


def strikes_25d(s, T):
    """25-delta put and call strikes for F = 1: N(d1) = 0.75 for the put, 0.25 for the call, and
    K = exp(-d1 sigma sqrt(T) + sigma^2 T / 2)."""
    sT = s * np.sqrt(T)
    return np.exp(norm.ppf(0.25) * sT + 0.5 * sT**2), np.exp(-norm.ppf(0.25) * sT + 0.5 * sT**2)


def check_strikes() -> None:
    """25-delta strikes: Black forward delta of the put is -0.25 and of the call +0.25."""
    s, T = 0.4, H / 252
    kp, kc = strikes_25d(s, T)
    assert abs(delta(1.0, kp, T, s, False) + 0.25) < 1e-9, delta(1.0, kp, T, s, False)
    assert abs(delta(1.0, kc, T, s, True) - 0.25) < 1e-9


def main() -> dict:
    check_strikes()
    df = build()
    on = {"always": pd.Series(True, index=df.index),
          "rv_falling": (df["ovx"] > df["rv10"]) & (df["rv10"] < df["rv21"])}
    structures = {"straddle": None, **{f"iron_fly_w{w}": w for w in WINGS}}
    res, pvals = {}, []
    for sname, w in structures.items():
        pnl_all = simulate(df, w)
        for rname, active in on.items():
            act = active.fillna(False) & pnl_all.notna()
            daily = pnl_all.where(act, 0.0).where(pnl_all.notna())
            traded = pnl_all[act]
            m = ev.mean_test(daily, H - 1)
            sharpes = [ev.sharpe(daily.fillna(0).iloc[o::H], 12) for o in range(H)]
            key = f"{sname}|{rname}"
            res[key] = {
                "per_trade_mean_pct": round(float(traded.mean()), 3),
                "per_trade_median_pct": round(float(traded.median()), 3),
                "win_rate": round(float((traded > 0).mean()), 3),
                "t_hac": round(m["t"], 2), "p": m["p"],
                "sharpe_monthly": round(float(np.nanmean(sharpes)), 2),
                "worst_trade_pct": round(float(traded.min()), 2),
                "periods": {f"{a}..{b}": round(float(traded.loc[a:b].mean()), 3) for a, b in PERIODS},
            }
            pvals.append(m["p"])
    for key, padj in zip(res, ev.holm(pvals), strict=True):
        res[key]["holm_p"] = round(padj, 4)
        res[key]["p"] = round(res[key]["p"], 4)
    out = {"results": res, "sample": [str(df.index[0].date()), str(df.index[-1].date())],
           "notes": "P&L in % of futures price per 21-day trade, delta-hedged daily, ATM sold at OVX-0.5, "
                    "25d wings bought at OVX+w+0.5; OVX is USO implied, a proxy for CL options"}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    r = main()
    for k, v in r["results"].items():
        print(f"{k:22s} mean {v['per_trade_mean_pct']:+.3f}% med {v['per_trade_median_pct']:+.3f}% "
              f"win {v['win_rate']:.2f} t {v['t_hac']:+.2f} holm {v['holm_p']:.3f} SR {v['sharpe_monthly']:+.2f} "
              f"worst {v['worst_trade_pct']:+.1f}% periods {v['periods']}")
