"""Small causal ML diagnostics. All outputs are descriptive or diagnostic; none is a return forecast.

Models are refit periodically on past data only, so a value at date t never depends on later observations.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.mixture import GaussianMixture

EPS = 1e-10


def _refit_blocks(n: int, train_window: int, refit_every: int, min_train: int):
    """Yield (train_slice, score_slice) pairs; every training row precedes every row it scores."""
    for start in range(min_train, n, refit_every):
        yield slice(max(0, start - train_window), start), slice(start, min(n, start + refit_every))


def regimes(
    returns: pd.Series,
    n_states: int = 3,
    train_window: int = 750,
    refit_every: int = 21,
    vol_window: int = 20,
    min_train: int = 250,
    random_state: int = 0,
) -> pd.DataFrame:
    """Volatility regime labels from a Gaussian mixture on [daily return, ``vol_window``-day realized vol].
    The mixture is refit every ``refit_every`` observations on the preceding ``train_window`` rows (at least
    ``min_train`` to start). States are ordered by their mean realized vol, 0 being the calmest. Returns
    ``state`` (nullable integer) and probabilities ``p0..p{n-1}``, missing during warm-up. This is a
    descriptive/diagnostic classification of current conditions, not a return forecast."""
    r = returns.dropna().sort_index()
    feats = pd.DataFrame({"ret": r, "vol": r.rolling(vol_window).std()}).dropna()
    x = feats.to_numpy(dtype=float)
    probs = np.full((len(x), n_states), np.nan)
    min_train = max(min(min_train, train_window), 10 * n_states)
    for train, score in _refit_blocks(len(x), train_window, refit_every, min_train):
        mean, std = x[train].mean(axis=0), x[train].std(axis=0)
        std[std == 0] = 1.0
        model = GaussianMixture(n_components=n_states, n_init=3, random_state=random_state)
        model.fit((x[train] - mean) / std)
        order = np.argsort(model.means_[:, 1])
        probs[score] = model.predict_proba((x[score] - mean) / std)[:, order]
    out = pd.DataFrame(probs, index=feats.index, columns=[f"p{i}" for i in range(n_states)]).reindex(returns.index)
    state = pd.Series(pd.NA, index=out.index, dtype="Int64")
    known = out.notna().all(axis=1)
    state[known] = out[known].to_numpy().argmax(axis=1)
    out.insert(0, "state", state)
    return out


def anomalies(
    features: pd.DataFrame,
    contamination: float = 0.02,
    train_window: int = 750,
    refit_every: int = 21,
    min_train: int = 250,
    random_state: int = 0,
) -> pd.Series:
    """Isolation Forest anomaly score per row, refit every ``refit_every`` observations on the preceding
    ``train_window`` rows. Higher means more anomalous; a score above 0 exceeds the ``contamination``
    quantile of its training window. NaN during warm-up and for rows with missing features. This is a
    descriptive/diagnostic measure of how unusual a day looks, not a return forecast."""
    clean = features.replace([np.inf, -np.inf], np.nan).dropna().sort_index()
    x = clean.to_numpy(dtype=float)
    score_values = np.full(len(x), np.nan)
    min_train = max(min(min_train, train_window), 20)
    for train, score in _refit_blocks(len(x), train_window, refit_every, min_train):
        model = IsolationForest(n_estimators=100, contamination=contamination, random_state=random_state)
        model.fit(x[train])
        score_values[score] = -model.decision_function(x[score])
    return pd.Series(score_values, index=clean.index, name="anomaly_score").reindex(features.index)


def har_forecast(prices: pd.Series, horizon: int = 5, min_train: int = 250) -> pd.DataFrame:
    """Forecast mean daily variance over the next ``horizon`` observations with a log-HAR model (1, 5 and
    22-day averages of squared log returns, expanding OLS with smearing correction) against RV22 and
    EWMA(0.94) baselines. A fit at date t only uses targets fully realised by t. Returns, per forecast date,
    daily variances ``har``, ``rv22``, ``ewma94`` and the realised ``target`` (NaN for the last ``horizon``
    dates), plus annualised decimal vols ``*_vol``. ``.attrs["summary"]`` holds mean QLIKE and annualised
    vol MAE (percentage points) per model over dates with a target; targets overlap when horizon > 1.
    Returns around non-positive prices are dropped. This is a diagnostic forecast of volatility, not a
    return forecast."""
    p = prices.dropna().sort_index()
    v = (np.log(p.where(p > 0)).diff() ** 2).dropna()
    models = ["har", "rv22", "ewma94"]
    feats = pd.DataFrame({
        "d": v,
        "w": v.rolling(5).mean(),
        "rv22": v.rolling(22).mean(),
        "ewma94": v.ewm(alpha=0.06, adjust=False).mean(),
    })
    target = v.rolling(horizon).mean().shift(-horizon).to_numpy()
    x = np.column_stack([np.ones(len(v)), np.log(feats[["d", "w", "rv22"]].to_numpy() + EPS)])
    z = np.log(target + EPS)
    first = 21  # first row with a full 22-observation average
    rows, dates = [], []
    for i in range(first + min_train + horizon - 1, len(v)):
        train = slice(first, i - horizon + 1)  # last training target ends at i
        beta = np.linalg.lstsq(x[train], z[train], rcond=None)[0]
        smear = np.exp(z[train] - x[train] @ beta).mean()
        rows.append((np.exp(x[i] @ beta) * smear, feats["rv22"].iat[i], feats["ewma94"].iat[i], target[i]))
        dates.append(v.index[i])
    out = pd.DataFrame(rows, columns=[*models, "target"], index=pd.DatetimeIndex(dates, name="date"), dtype=float)
    out[models] = out[models].clip(lower=EPS)
    scored = out.dropna(subset=["target"])
    summary = {"horizon": horizon, "n": len(scored), "models": {}}
    for m in models:
        qlike = np.log(scored[m]) + scored["target"] / scored[m]
        mae = 100 * np.abs(np.sqrt(252 * scored[m]) - np.sqrt(252 * scored["target"]))
        summary["models"][m] = {"qlike": float(qlike.mean()), "vol_mae_pp": float(mae.mean())}
    for m in models:
        out[f"{m}_vol"] = np.sqrt(252 * out[m])
    out.attrs["summary"] = summary
    return out
