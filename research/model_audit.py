"""Audit of the platform's models: does each one tell a desk something, out of sample, that it claims to?

Only models that make a forward-looking claim are tested; descriptive readouts (z-scores, seasonal range,
percentiles, distribution fits, Monte Carlo, curve fit) are kept as descriptions. Every test is walk-forward:
the model is fitted on data up to t exactly as the platform fits it, and scored on what happened after t.

  A. Spreads (continuous front spreads of the Monitor, roll days removed with edge.roll_adjust), every 5 days:
     ou_forecast   OU 20-day expected change vs a zero forecast (OOS R², sign hit rate when non-zero)
     mr_label      the card's "mean-reverting" label (ADF p < 0.10 or VR < 0.9, half-life <= 120): when |z| >= 2,
                   does a labelled spread revert more over 20 days than an unlabelled one?
     vr_hurst      VR(10) < 0.9 or Hurst < 0.45 should mean the next 10 days reverse the last 10; VR > 1.1 or
                   Hurst > 0.55 that they extend
  B. Products CL, BZ, HO, RB, NG (log returns, roll days removed), every 10 days:
     regime / anomaly / markov   do the GMM stressed-state probability, the Isolation Forest score or the Markov
                   stressed probability improve a forecast of next-21-day realized vol beyond log RV20?
     ou_price      the historical AR(1) on log prices (Models screen "mean-reverting price"): 21-day log price
                   forecast vs a random walk

Run: python -m research.model_audit   (writes research/results/model_audit.json; ~10 minutes)
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from energylab import evaluation as ev
from energylab.data import yahoo
from energylab.edge import roll_adjust
from energylab.monitor import models, spreads, stats
from energylab.stochastic import clean_returns, fit_markov, fit_ou_log

OUT = Path(__file__).resolve().parent / "results" / "model_audit.json"
SYMBOLS = ["CL", "BZ", "HO", "RB", "NG"]
START = "2015-01-01"
warnings.filterwarnings("ignore")


def prices() -> pd.DataFrame:
    return pd.DataFrame({s: yahoo.history(s, start=START)["close"] for s in SYMBOLS})


def spread_series() -> dict[str, pd.Series]:
    sp = spreads.compute(prices())
    out = {}
    for name in sp.columns:
        legs = list(spreads.SPREADS[name].legs)
        s = sp[name].dropna()
        if len(s) > 1500:
            out[name] = roll_adjust(s, legs)
    return out


def audit_spreads(series: dict[str, pd.Series], step: int = 5) -> dict:
    rows = []
    for name, s in series.items():
        x = s.to_numpy()
        z = stats.rolling_z(s, 252, min_periods=200).to_numpy()
        for t in range(504, len(s) - 20, step):
            hist = s.iloc[: t + 1]
            ou = models.ou_fit(hist, window=252, horizon=20)
            vr = models.variance_ratio(hist, q=10, window=504)
            hu = models.hurst(hist, window=504)
            adf_p = stats.adf(hist.tail(252))["pvalue"]  # as the scorecard: ADF on the roll-spliced level
            hl = ou["half_life"]
            reverting = (adf_p < 0.10 or (np.isfinite(vr["vr"]) and vr["vr"] < 0.9)) and not (np.isfinite(hl) and hl > 120)
            d20 = x[t + 20] - x[t]
            scale = np.nanstd(np.diff(x[t - 251: t + 1])) * np.sqrt(20)
            rows.append({
                "spread": name, "date": s.index[t], "f_ou": ou["expected_change"] if np.isfinite(ou["expected_change"]) else 0.0,
                "d20": d20, "scale": scale, "z": z[t], "reverting": bool(reverting),
                "vr": vr["vr"], "hurst": hu, "past10": x[t] - x[t - 10], "next10": x[t + 10] - x[t],
            })
    df = pd.DataFrame(rows)
    df = df[df["scale"] > 0]
    out = {"n_obs": len(df), "spreads": sorted(series)}

    # ou_forecast: normalised by each spread's 20-day move scale so spreads pool
    y, f = df["d20"] / df["scale"], df["f_ou"] / df["scale"]
    nz = f != 0
    out["ou_forecast"] = {
        "oos_r2_vs_zero": round(ev.oos_r2(y, f, y * 0), 4),
        "share_with_forecast": round(float(nz.mean()), 3),
        "sign_hit_when_forecast": round(float((np.sign(f[nz]) == np.sign(y[nz])).mean()), 3),
        "per_spread_r2": {k: round(ev.oos_r2(g["d20"] / g["scale"], g["f_ou"] / g["scale"], g["d20"] * 0), 3)
                          for k, g in df.groupby("spread")},
    }

    # mr_label: reversion = -sign(z) * d20 / scale on stretched days
    st = df[df["z"].abs() >= 2].copy()
    st["rev"] = -np.sign(st["z"]) * st["d20"] / st["scale"]
    lab = {}
    for flag, g in st.groupby("reverting"):
        m = ev.mean_test(g["rev"], lags=3)
        lab["labelled_mean_reverting" if flag else "labelled_persistent"] = {
            "n": m["n"], "mean_reversion_in_sd": round(m["mean"], 3), "t": round(m["t"], 2)}
    a = st.loc[st["reverting"], "rev"]
    b = st.loc[~st["reverting"], "rev"]
    lab["difference"] = round(float(a.mean() - b.mean()), 3) if len(a) and len(b) else None
    out["mr_label"] = lab

    # vr_hurst: continuation = sign(past10) * next10 / scale
    df["cont"] = np.sign(df["past10"]) * df["next10"] / (df["scale"] / np.sqrt(2))
    groups = {"vr<0.9": df["vr"] < 0.9, "vr>1.1": df["vr"] > 1.1, "0.9<=vr<=1.1": df["vr"].between(0.9, 1.1),
              "hurst<0.45": df["hurst"] < 0.45, "hurst>0.55": df["hurst"] > 0.55}
    out["vr_hurst"] = {k: {"n": int(m.sum()), "continuation": round(float(df.loc[m, "cont"].mean()), 3),
                           "t": round(ev.mean_test(df.loc[m, "cont"], lags=1)["t"], 2)} for k, m in groups.items()}
    return out


def audit_products(step: int = 10) -> dict:
    px = prices()
    res = {}
    for sym in SYMBOLS:
        p = px[sym].dropna()
        p = p[p > 0]
        r = clean_returns(p, sym)  # roll days dropped
        r = r.reindex(p.index.intersection(r.index))
        rows = []
        lr2 = r**2
        for t in range(1000, len(r) - 21, step):
            hist = r.iloc[: t + 1]
            rv20 = np.sqrt(252 * lr2.iloc[t - 19: t + 1].mean())
            fwd = np.sqrt(252 * lr2.iloc[t + 1: t + 22].mean())
            reg = models.current_regime(hist)
            an = models.current_anomaly(hist)
            rows.append({"date": r.index[t], "y": np.log(fwd), "lrv20": np.log(rv20),
                         "p_stress": reg["probs"][-1] if reg["probs"] else np.nan,
                         "anomaly": max(an) if an else np.nan})
        d = pd.DataFrame(rows).set_index("date").dropna()
        base = ev.walk_forward_ols(d[["lrv20"]], d["y"], horizon=3, min_train=60, refit_every=1)
        out = {"n": len(d)}
        for extra in ("p_stress", "anomaly"):
            f = ev.walk_forward_ols(d[["lrv20", extra]], d["y"], horizon=3, min_train=60, refit_every=1)
            out[extra] = {"oos_r2_vs_rv20": round(ev.oos_r2(d["y"], f, base), 4),
                          "dm_t": round(ev.diebold_mariano(d["y"], f, base, horizon=3)["t"], 2)}
        # historical AR(1) on log price (back-adjusted by cumulating clean returns), 21-day forecast vs random walk
        lvl = np.log(p.iloc[0]) + r.fillna(0).cumsum()
        lvl = lvl.dropna()
        err_ou, err_rw = [], []
        for t in range(756, len(lvl) - 21, step):
            fit = fit_ou_log(np.exp(lvl.iloc[: t + 1]), window=756)
            last = lvl.iloc[t]
            if fit.get("kappa"):
                b = fit["b"]
                theta = np.log(fit["theta"])
                fc = theta + (last - theta) * b**21
            else:
                fc = last
            err_ou.append((lvl.iloc[t + 21] - fc) ** 2)
            err_rw.append((lvl.iloc[t + 21] - last) ** 2)
        out["ou_price_oos_r2_vs_rw"] = round(1 - np.sum(err_ou) / np.sum(err_rw), 4)
        res[sym] = out
    return res


def audit_markov(step: int = 42) -> dict:
    """Markov stressed probability (CL only: the fit is slow) as an extra vol predictor beyond log RV20."""
    p = prices()["CL"].dropna()
    p = p[p > 0]
    r = clean_returns(p, "CL")
    rows = []
    for t in range(1500, len(r) - 21, step):
        hist = r.iloc[: t + 1]
        try:
            fit = fit_markov(hist, window=2520)
        except Exception:  # noqa: BLE001
            continue
        ps = fit["p_stressed"]
        rv20 = np.sqrt(252 * (r.iloc[t - 19: t + 1] ** 2).mean())
        fwd = np.sqrt(252 * (r.iloc[t + 1: t + 22] ** 2).mean())
        rows.append({"date": r.index[t], "y": np.log(fwd), "lrv20": np.log(rv20), "p": ps})
    d = pd.DataFrame(rows).set_index("date").dropna()
    if len(d) < 30:
        return {"n": len(d), "note": "not enough fits"}
    base = ev.walk_forward_ols(d[["lrv20"]], d["y"], horizon=1, min_train=20, refit_every=1)
    f = ev.walk_forward_ols(d[["lrv20", "p"]], d["y"], horizon=1, min_train=20, refit_every=1)
    return {"n": len(d), "oos_r2_vs_rv20": round(ev.oos_r2(d["y"], f, base), 4),
            "dm_t": round(ev.diebold_mariano(d["y"], f, base)["t"], 2)}


def main() -> dict:
    res = {"spreads": audit_spreads(spread_series()), "products": audit_products(), "markov_cl": audit_markov()}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2, default=str))
    return res


if __name__ == "__main__":
    print(json.dumps(main(), indent=1, default=str))
