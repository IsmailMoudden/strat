"""Measurement tools for research results: HAC t-stats, out-of-sample R², Diebold-Mariano, walk-forward OLS
and sample-half splits. Everything here is causal by construction or says where it is not."""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
import pandas as pd


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def hac_var_mean(x: np.ndarray, lags: int) -> float:
    """Newey-West (Bartlett) variance of the sample mean of ``x``."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 2:
        return float("nan")
    e = x - x.mean()
    s = e @ e / n
    for k in range(1, min(lags, n - 1) + 1):
        s += 2.0 * (1.0 - k / (lags + 1.0)) * (e[k:] @ e[:-k]) / n
    return s / n


def mean_test(x, lags: int = 0) -> dict:
    """Mean, HAC t-stat (``lags`` = overlap of the observations, e.g. horizon - 1), two-sided normal p-value,
    median, share positive and count."""
    a = np.asarray(pd.Series(x).dropna(), dtype=float)
    if len(a) < 3:
        return {"n": len(a), "mean": float("nan"), "t": float("nan"), "p": float("nan")}
    v = hac_var_mean(a, lags)
    t = a.mean() / math.sqrt(v) if v > 0 else float("nan")
    return {"n": len(a), "mean": float(a.mean()), "median": float(np.median(a)), "t": float(t),
            "p": 2 * _norm_sf(abs(t)) if math.isfinite(t) else float("nan"), "pos": float((a > 0).mean())}


def oos_r2(y, forecast, benchmark) -> float:
    """Out-of-sample R² of ``forecast`` against ``benchmark`` (Campbell-Thompson): 1 - SSE(f) / SSE(bench)."""
    df = pd.concat([pd.Series(y), pd.Series(forecast), pd.Series(benchmark)], axis=1).dropna()
    y_, f_, b_ = (df.iloc[:, i].to_numpy() for i in range(3))
    sse_b = ((y_ - b_) ** 2).sum()
    return float(1.0 - ((y_ - f_) ** 2).sum() / sse_b) if sse_b > 0 else float("nan")


def diebold_mariano(y, f1, f2, horizon: int = 1) -> dict:
    """Diebold-Mariano test of equal squared-error accuracy. ``d`` = e1² - e2², so a negative mean and t
    favour forecast 1. HAC lags = horizon - 1 for overlapping horizons."""
    df = pd.concat([pd.Series(y), pd.Series(f1), pd.Series(f2)], axis=1).dropna()
    d = (df.iloc[:, 0] - df.iloc[:, 1]) ** 2 - (df.iloc[:, 0] - df.iloc[:, 2]) ** 2
    r = mean_test(d, lags=max(horizon - 1, 0))
    return {"n": r["n"], "mean_d": r["mean"], "t": r["t"], "p": r["p"]}


def walk_forward_ols(
    X: pd.DataFrame, y: pd.Series, *, horizon: int, min_train: int = 750, refit_every: int = 21,
) -> pd.Series:
    """Expanding-window OLS forecasts of ``y`` (target known ``horizon`` rows after its date). At each refit
    date t the model is fitted only on rows s with s + horizon <= t, so no target overlapping t is used.
    Returns forecasts aligned on X's index (NaN before ``min_train`` usable rows)."""
    df = pd.concat([X, y.rename("_y")], axis=1)
    feats = list(X.columns)
    ok_x = df[feats].notna().all(axis=1).to_numpy()
    yv = df["_y"].to_numpy(dtype=float)
    Xv = np.column_stack([np.ones(len(df)), df[feats].to_numpy(dtype=float)])
    out = np.full(len(df), np.nan)
    beta = None
    for t in range(len(df)):
        if (t - min_train) % refit_every == 0 or beta is None:
            end = t - horizon + 1  # rows < end have their target fully observed by t
            if end > 0:
                m = ok_x[:end] & np.isfinite(yv[:end])
                if m.sum() >= min_train:
                    beta, *_ = np.linalg.lstsq(Xv[:end][m], yv[:end][m], rcond=None)
        if beta is not None and ok_x[t]:
            out[t] = Xv[t] @ beta
    return pd.Series(out, index=df.index, name="forecast")


def halves(x: pd.Series, lags: int = 0) -> dict:
    """mean_test on the first and second half of the (date-ordered) sample."""
    s = pd.Series(x).dropna().sort_index()
    mid = len(s) // 2
    return {"first": mean_test(s.iloc[:mid], lags), "second": mean_test(s.iloc[mid:], lags),
            "split": str(s.index[mid].date()) if len(s) and hasattr(s.index[mid], "date") else None}


def holm(pvalues: Sequence[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values, same order as the input."""
    p = np.asarray(pvalues, dtype=float)
    order = np.argsort(p)
    m = len(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p[i]))
        adj[i] = running
    return adj.tolist()


def sharpe(pnl: pd.Series, periods_per_year: float) -> float:
    s = pd.Series(pnl).dropna()
    sd = s.std(ddof=1)
    return float(s.mean() / sd * math.sqrt(periods_per_year)) if sd > 0 else float("nan")
