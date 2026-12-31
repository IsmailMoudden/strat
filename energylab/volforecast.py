"""Forecast of next-month WTI realized vol from OVX, debiased out of sample.

OVX (Cboe, USO options, 30 days) is an implied vol: it sits above the realized vol that follows (the variance
premium), so it is a biased forecast as quoted. A log regression of realized vol on OVX, re-estimated every
21 days on targets known at the time, removes the bias. In research/vol_forecast_race.py (2010-2026, out of
sample) this beat a log-HAR on realized vol by 26% of R² (Diebold-Mariano t = -4.9), and adding the HAR terms to
it did not help. Realized vol is measured on the roll-clean front CL position (energylab.rolled).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from energylab import evaluation as ev
from energylab.data import fred
from energylab.rolled import forward_realized_vol, realized_vol, rolled

HORIZON = 21


def ovx_forecast(horizon: int = HORIZON, min_train: int = 750, refit_every: int = 21) -> pd.DataFrame:
    """Daily table: ``ovx`` (decimal), ``forecast`` (debiased OVX forecast of realized vol over the next
    ``horizon`` trading days, decimal, with a lognormal smearing correction), ``har`` (log-HAR forecast on the
    same footing), ``realized_fwd`` (what happened, NaN for the last ``horizon`` days) and ``rv22``.
    ``.attrs["summary"]``: out-of-sample R² of the forecast against HAR, RMSE in logs, the last coefficients
    and the premium of OVX over the forecast today."""
    cl = rolled("CL")
    ovx = fred.series("OVXCLS", start="2007-01-01").rename("ovx") / 100
    df = cl[["ret"]].join(ovx, how="inner")
    feats = pd.DataFrame({"lovx": np.log(df["ovx"])}, index=df.index)
    har = pd.DataFrame({f"lrv{w}": np.log(realized_vol(df["ret"], w)) for w in (5, 22, 66)})
    y = np.log(forward_realized_vol(df["ret"], horizon))
    feats, har, y = (x.replace([np.inf, -np.inf], np.nan) for x in (feats, har, y))
    f_ovx = ev.walk_forward_ols(feats, y, horizon=horizon, min_train=min_train, refit_every=refit_every)
    f_har = ev.walk_forward_ols(har, y, horizon=horizon, min_train=min_train, refit_every=refit_every)
    # smearing: mean of exp(residual) over residuals known at each date (expanding, lagged by the horizon)
    smear = np.exp(y - f_ovx).shift(horizon).expanding(min_periods=250).mean()
    out = pd.DataFrame({
        "ovx": df["ovx"], "forecast": np.exp(f_ovx) * smear, "har": np.exp(f_har) * smear,
        "realized_fwd": np.exp(y), "rv22": np.exp(har["lrv22"]),
    })
    scored = pd.concat([y, f_ovx, f_har], axis=1).dropna()
    d = pd.concat([feats["lovx"], y], axis=1).dropna()
    beta = np.polyfit(d.iloc[:, 0], d.iloc[:, 1], 1) if len(d) > 30 else [np.nan, np.nan]
    last = out.dropna(subset=["forecast"]).iloc[-1] if out["forecast"].notna().any() else None
    out.attrs["summary"] = {
        "horizon": horizon,
        "n_scored": len(scored),
        "oos_r2_vs_har": ev.oos_r2(scored.iloc[:, 0], scored.iloc[:, 1], scored.iloc[:, 2]),
        "rmse_log": float(np.sqrt(((scored.iloc[:, 0] - scored.iloc[:, 1]) ** 2).mean())) if len(scored) else None,
        "rmse_log_har": float(np.sqrt(((scored.iloc[:, 0] - scored.iloc[:, 2]) ** 2).mean())) if len(scored) else None,
        "slope_full_sample": float(beta[0]), "const_full_sample": float(beta[1]),
        "premium_today": float(last["ovx"] - last["forecast"]) if last is not None else None,
        "asof": str(out.index[-1].date()),
    }
    return out
