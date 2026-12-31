"""Test 2: what forecasts next-month WTI realized vol best, out of sample: history (HAR), OVX, or both?

Target: log realized vol of the roll-clean front CL position over the next 21 trading days (energylab.rolled).
Forecasts at the close of day t (all walk-forward, expanding window, refitted every 21 days, trained only on
targets fully observed by t):
  rw        log RV22 today (random walk, no fit)
  ovx_raw   log OVX today (implied vol as is, no fit; biased upward by the variance premium)
  har       log RV5, log RV22, log RV66
  ovx       log OVX (debiased by the regression)
  har_ovx   HAR + log OVX
Scored with out-of-sample R² against HAR and Diebold-Mariano tests (HAC, 20 lags), on the full out-of-sample
window and by period.

Run: python -m research.vol_forecast_race   (writes research/results/vol_forecast_race.json)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from energylab import evaluation as ev
from energylab.data import fred
from energylab.rolled import forward_realized_vol, realized_vol, rolled

H = 21
OUT = Path(__file__).resolve().parent / "results" / "vol_forecast_race.json"
PERIODS = [("2010-01", "2014-06"), ("2014-07", "2020-12"), ("2021-01", "2026-12")]
MODELS = {"har": ["lrv5", "lrv22", "lrv66"], "ovx": ["lovx"], "har_ovx": ["lrv5", "lrv22", "lrv66", "lovx"]}


def build() -> pd.DataFrame:
    cl = rolled("CL")
    ovx = fred.series("OVXCLS", start="2007-01-01").rename("ovx")
    df = cl[["ret"]].join(ovx, how="inner")
    for w in (5, 22, 66):
        df[f"lrv{w}"] = np.log(realized_vol(df["ret"], w))
    df["lovx"] = np.log(df["ovx"] / 100)
    df["y"] = np.log(forward_realized_vol(df["ret"], H))
    return df.replace([np.inf, -np.inf], np.nan)


def forecasts(df: pd.DataFrame) -> pd.DataFrame:
    f = pd.DataFrame(index=df.index)
    f["rw"] = df["lrv22"]
    f["ovx_raw"] = df["lovx"]
    for name, cols in MODELS.items():
        f[name] = ev.walk_forward_ols(df[cols], df["y"], horizon=H, min_train=750, refit_every=21)
    return f


def score(y: pd.Series, f: pd.DataFrame) -> dict:
    common = pd.concat([y, f], axis=1).dropna().index
    y, f = y.loc[common], f.loc[common]
    out = {"n": len(common), "start": str(common[0].date()), "end": str(common[-1].date())}
    for m in f.columns:
        out[m] = {
            "rmse_log": round(float(np.sqrt(((y - f[m]) ** 2).mean())), 4),
            "oos_r2_vs_har": round(ev.oos_r2(y, f[m], f["har"]), 4),
            "dm_vs_har": {k: round(v, 4) if isinstance(v, float) else v
                          for k, v in ev.diebold_mariano(y, f[m], f["har"], horizon=H).items()},
        }
    return out


def main() -> dict:
    df = build()
    f = forecasts(df)
    res = {"full": score(df["y"], f)}
    for a, b in PERIODS:
        res[f"{a}..{b}"] = score(df["y"].loc[a:b], f.loc[a:b])
    # last fitted coefficients of the combined model, for reading (full-sample fit, not used in scoring)
    d = df[MODELS["har_ovx"] + ["y"]].dropna()
    X = np.column_stack([np.ones(len(d)), d[MODELS["har_ovx"]].to_numpy()])
    beta, *_ = np.linalg.lstsq(X, d["y"].to_numpy(), rcond=None)
    res["har_ovx_full_sample_beta"] = dict(zip(["const"] + MODELS["har_ovx"], [round(float(b), 3) for b in beta],
                                               strict=True))
    res["notes"] = ("log annualised vol; OVX = USO 30d implied (FRED OVXCLS); RV from roll-clean front CL; "
                    "expanding window from 750 days, refit every 21 days, training targets observed by t")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2))
    return res


if __name__ == "__main__":
    r = main()
    for period, s in r.items():
        if not isinstance(s, dict) or "n" not in s:
            continue
        print(f"\n== {period}  n={s['n']} ({s['start']}..{s['end']})")
        for m in ("rw", "ovx_raw", "har", "ovx", "har_ovx"):
            x = s[m]
            print(f"{m:8s} rmse {x['rmse_log']:.4f}  R2oos vs HAR {x['oos_r2_vs_har']:+.3f}  "
                  f"DM t {x['dm_vs_har']['t'] if x['dm_vs_har']['t'] == x['dm_vs_har']['t'] else float('nan'):+.2f}"
                  f"  p {x['dm_vs_har']['p']}")
    print("\nbeta", r["har_ovx_full_sample_beta"])
