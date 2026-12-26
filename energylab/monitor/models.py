"""Model readouts for the monitor: where each series stands and how it has behaved.

Everything here is causal (fit on data up to the last observation) and descriptive. Nothing is a return
forecast: an OU "expected path" is what the fitted mean-reversion model implies if the past year's
dynamics persist, which is exactly the assumption a desk should question.

References (for the method, not for any parameter value):
- Ornstein-Uhlenbeck / AR(1) mean reversion: Schwartz (1997), J. Finance; s-score as in Avellaneda & Lee
  (2010), Quantitative Finance.
- Variance ratio test: Lo & MacKinlay (1988), Review of Financial Studies (heteroskedasticity-robust z).
- Dynamic hedge ratio by Kalman filter: state-space spread models as in Elliott, van der Hoek & Malcolm
  (2005), Quantitative Finance.
- Seasonal range: the 5-year min/max/mean band used on energy desks; seasonality in forward curves is
  discussed in Borovkova & Geman (2006), Review of Derivatives Research.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.mixture import GaussianMixture

from energylab.monitor import stats


def ou_fit(s: pd.Series, window: int = 252, horizon: int = 20, skip=None) -> dict:
    """Fit ``x_t = a + phi x_{t-1} + e`` on the last ``window`` observations. Returns the long-run mean
    ``mu``, ``phi``, the stationary std ``sigma_eq``, ``half_life`` (observations), the ``s_score``
    ``(x - mu) / sigma_eq`` and the model-implied value and change after ``horizon`` observations. Values
    are NaN when the series is not mean-reverting over the window (``phi`` outside (0, 1), a half-life longer than half the window, or a long-run mean outside the observed range). Pairs ending on
    a ``skip`` date (roll days) are left out of the regression."""
    tail = s.dropna().tail(window)
    x = tail.to_numpy(dtype=float)
    nan = {"mu": np.nan, "phi": np.nan, "sigma_eq": np.nan, "half_life": np.nan, "s_score": np.nan,
           "horizon": horizon, "expected": np.nan, "expected_change": np.nan, "n": len(x)}
    if len(x) < 60 or np.ptp(x) == 0:
        return nan
    lag, cur = stats.ar1_pairs(tail, skip)
    if len(cur) < 30 or np.ptp(lag) == 0:
        return nan
    phi, a = np.polyfit(lag, cur, 1)
    if not 0 < phi < 1:
        return {**nan, "phi": float(phi)}
    resid = cur - (a + phi * lag)
    mu = a / (1 - phi)
    hl = -np.log(2) / np.log(phi)
    if hl > len(x) / 2 or not (x.min() <= mu <= x.max()):
        # too slow to be estimated on this window, or a long-run mean outside the observed range: a
        # near-unit-root fit whose mean and s-score would be extrapolation, not information
        return {**nan, "phi": float(phi), "half_life": float(hl)}
    sigma_eq = resid.std(ddof=2) / np.sqrt(1 - phi**2)
    last = x[-1]
    expected = mu + (last - mu) * phi**horizon
    return {"mu": float(mu), "phi": float(phi), "sigma_eq": float(sigma_eq),
            "half_life": float(hl), "s_score": float((last - mu) / sigma_eq),
            "horizon": horizon, "expected": float(expected), "expected_change": float(expected - last),
            "n": len(x)}


def ou_path(s: pd.Series, steps: int = 60, window: int = 252, skip=None) -> dict | None:
    """Model-implied mean path and +/- 1 sigma band over the next ``steps`` observations from an OU fit,
    or None when the series is not mean-reverting over the window."""
    fit = ou_fit(s, window, skip=skip)
    if not np.isfinite(fit["mu"]):
        return None
    phi, mu, last = fit["phi"], fit["mu"], float(s.dropna().iloc[-1])
    k = np.arange(1, steps + 1)
    mean = mu + (last - mu) * phi**k
    sd = fit["sigma_eq"] * np.sqrt(1 - phi ** (2 * k))
    return {"step": k.tolist(), "mean": mean.tolist(), "upper": (mean + sd).tolist(), "lower": (mean - sd).tolist()}


def variance_ratio(s: pd.Series, q: int = 10, window: int = 504) -> dict:
    """Lo-MacKinlay variance ratio of ``q``-period to 1-period changes over the last ``window``
    observations, with the heteroskedasticity-robust z statistic. VR < 1 means changes partly reverse
    (mean reversion), VR > 1 means they persist (trend)."""
    x = s.dropna().tail(window).to_numpy(dtype=float)
    n = len(x) - 1
    if n < 4 * q:
        return {"q": q, "vr": np.nan, "z": np.nan, "pvalue": np.nan}
    d = np.diff(x)
    mu = d.mean()
    var1 = ((d - mu) ** 2).sum() / (n - 1)
    dq = x[q:] - x[:-q]
    m = q * (n - q + 1) * (1 - q / n)
    varq = ((dq - q * mu) ** 2).sum() / m
    if var1 == 0:
        return {"q": q, "vr": np.nan, "z": np.nan, "pvalue": np.nan}
    vr = varq / var1
    e2 = (d - mu) ** 2
    theta = 0.0
    for j in range(1, q):
        delta = (e2[j:] * e2[:-j]).sum() / (e2.sum() ** 2)
        theta += (2 * (q - j) / q) ** 2 * delta
    z = (vr - 1) / np.sqrt(theta) if theta > 0 else np.nan
    from scipy.stats import norm

    return {"q": q, "vr": float(vr), "z": float(z), "pvalue": float(2 * norm.sf(abs(z))) if np.isfinite(z) else np.nan}


def hurst(s: pd.Series, window: int = 504, lags: range = range(2, 41)) -> float:
    """Hurst exponent from the scaling of lagged-difference dispersion, ``std(x_{t+l} - x_t) ~ l^H``,
    over the last ``window`` observations: about 0.5 random walk, below mean-reverting, above trending."""
    x = s.dropna().tail(window).to_numpy(dtype=float)
    if len(x) < 4 * max(lags):
        return float("nan")
    tau = [np.std(x[lag:] - x[:-lag]) for lag in lags]
    if min(tau) <= 0:
        return float("nan")
    return float(np.polyfit(np.log(list(lags)), np.log(tau), 1)[0])


def kalman_hedge(y: pd.Series, x: pd.Series, delta: float = 1e-4, obs_var: float | None = None) -> pd.DataFrame:
    """Time-varying regression ``y_t = alpha_t + beta_t x_t + e_t`` with random-walk coefficients, filtered
    forward (each estimate uses data up to t; noise is set from the first 30 rows). ``delta`` sets how fast coefficients may drift. Returns
    ``alpha``, ``beta``, the one-step innovation ``resid`` and its standardised value ``z``."""
    f = pd.concat([y.rename("y"), x.rename("x")], axis=1, join="inner").dropna()
    if len(f) < 30:
        return pd.DataFrame(columns=["alpha", "beta", "resid", "z"])
    yv, xv = f["y"].to_numpy(float), f["x"].to_numpy(float)
    # Observation noise from the warm-up window only, so no estimate depends on later data.
    if obs_var is None:
        warm = yv[:30] - np.polyval(np.polyfit(xv[:30], yv[:30], 1), xv[:30])
        obs_var = float(np.var(warm)) or float(np.var(np.diff(yv[:30]))) or 1.0
    ve = obs_var
    vw = delta / (1 - delta) * np.eye(2)
    theta, p = np.zeros(2), np.eye(2)
    theta[1] = np.polyfit(xv[:30], yv[:30], 1)[0]
    theta[0] = yv[:30].mean() - theta[1] * xv[:30].mean()
    out = np.full((len(f), 4), np.nan)
    for t in range(len(f)):
        h = np.array([1.0, xv[t]])
        r = p + vw
        e = yv[t] - h @ theta
        q = h @ r @ h + ve
        k = r @ h / q
        theta = theta + k * e
        p = r - np.outer(k, h) @ r
        out[t] = (theta[0], theta[1], e, e / np.sqrt(q))
    return pd.DataFrame(out, index=f.index, columns=["alpha", "beta", "resid", "z"])


def current_regime(changes: pd.Series, train_window: int = 750, n_states: int = 3, vol_window: int = 20) -> dict:
    """Vol regime of the latest observation from a Gaussian mixture on [change, rolling vol] fit on the
    preceding ``train_window`` rows (the latest row is scored, not trained on). States ordered by vol."""
    r = changes.dropna()
    feats = pd.DataFrame({"ret": r, "vol": r.rolling(vol_window).std()}).dropna().to_numpy(float)
    if len(feats) < 10 * n_states + 1:
        return {"state": None, "probs": None}
    train, last = feats[-train_window - 1:-1], feats[-1:]
    mean, std = train.mean(axis=0), train.std(axis=0)
    std[std == 0] = 1.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        gm = GaussianMixture(n_components=n_states, n_init=3, random_state=0).fit((train - mean) / std)
    order = np.argsort(gm.means_[:, 1])
    probs = gm.predict_proba((last - mean) / std)[0][order]
    return {"state": int(probs.argmax()), "probs": [float(v) for v in probs]}


def current_anomaly(changes: pd.Series, train_window: int = 750, recent: int = 5) -> list[float]:
    """Isolation Forest scores of the last ``recent`` days against the ``train_window`` days before them.
    Above 0 means more unusual than ~98% of the training days."""
    r = changes.dropna()
    feats = pd.DataFrame({"ret": r, "absret": r.abs(), "vol20": r.rolling(20).std()}).dropna().to_numpy(float)
    if len(feats) < 60 + recent:
        return []
    train, test = feats[-train_window - recent:-recent], feats[-recent:]
    model = IsolationForest(n_estimators=200, contamination=0.02, random_state=0).fit(train)
    return [float(v) for v in -model.decision_function(test)]


def seasonal_range(s: pd.Series, years: int = 5) -> dict:
    """The current calendar year of ``s`` against the min/max/mean of the ``years`` previous calendar
    years on the same day of year (Feb 29 folded onto Feb 28), the classic desk seasonal chart. Also
    returns last year's line."""
    c = s.dropna()
    if c.empty:
        return {"year": None, "doy": [], "current": [], "last_year": [], "min": [], "max": [], "mean": []}
    year = c.index[-1].year
    frame = pd.DataFrame({"v": c.values, "year": c.index.year,
                          "doy": [min(d.dayofyear - (1 if d.is_leap_year and d.dayofyear > 59 else 0), 365)
                                  for d in c.index]})
    wide = frame.pivot_table(index="doy", columns="year", values="v", aggfunc="last")
    wide = wide.reindex(range(1, 366)).interpolate(limit=5, limit_area="inside")
    past = [y for y in range(year - years, year) if y in wide.columns]
    ref = wide[past] if past else pd.DataFrame(index=wide.index)
    enough = ref.notna().sum(axis=1) >= max(2, len(past) - 1)

    def col(v: pd.Series) -> list:
        return [None if pd.isna(a) else round(float(a), 4) for a in v]

    return {
        "year": year, "years": past, "doy": list(range(1, 366)),
        "current": col(wide[year]) if year in wide else [],
        "last_year": col(wide[year - 1]) if year - 1 in wide else [],
        "min": col(ref.min(axis=1).where(enough)), "max": col(ref.max(axis=1).where(enough)),
        "mean": col(ref.mean(axis=1).where(enough)),
    }


def classify(z: float | None, z_seas: float | None, adf_p: float | None, hl: float | None,
             vr: float | None) -> dict:
    """A plain-language state for a watch card: how far from normal, which side, and whether the past
    year looks mean-reverting or persistent. Thresholds are conventional (2 sigma, ADF 10%)."""
    zs = [abs(v) for v in (z, z_seas) if v is not None and np.isfinite(v)]
    m = max(zs) if zs else 0.0
    level = "extreme" if m >= 3 else "stretched" if m >= 2 else "elevated" if m >= 1.25 else "normal"
    ref = z if z is not None and np.isfinite(z) else (z_seas or 0.0)
    side = "rich" if ref > 0 else "cheap"
    reverting = (adf_p is not None and adf_p < 0.10) or (vr is not None and vr < 0.9)
    if hl is not None and np.isfinite(hl) and hl > 120:
        reverting = False
    behaviour = "mean-reverting" if reverting else "persistent"
    return {"level": level, "side": side, "behaviour": behaviour, "priority": float(m)}


def scorecard(s: pd.Series, z_window: int = 252, seasonal: bool = True, skip=None, level: pd.Series | None = None) -> dict:
    """All readouts for one spread or price series, computed on its daily history. For a single pair of
    contracts (a calendar spread) pass a short ``z_window`` and ``seasonal=False``: over a long window
    its value mostly reflects the time left to expiry, and it has no multi-year seasonal history.

    ``skip`` are the roll days of a continuous futures series. Level readouts (z-scores, percentile, range)
    use the quoted levels; everything built on daily changes (OU and half-life regressions, variance ratio,
    Hurst, ADF, realized vol, regime, anomaly) leaves the roll-day changes out, since they are switches of
    contract rather than market moves.

    ``level`` is the series to use for level readouts when ``s`` is not always the quoted spread (a spread
    of continuous series whose legs sometimes deliver in different months): the comparable dates only,
    with ``z_window`` scaled to about one year of them."""
    s = s.dropna()
    lv = level.dropna() if level is not None else s
    recent = s.tail(252)
    lrecent = lv[lv.index >= lv.index[-1] - pd.DateOffset(years=1)] if len(lv) else lv
    moves = stats.spliced(s, skip)
    if level is not None:
        lskip = stats.level_gaps(lv, s.index).union(skip if skip is not None else pd.DatetimeIndex([]))
        ou = ou_fit(lv, window=z_window, skip=lskip)
    else:
        lskip = skip
        ou = ou_fit(s, skip=skip)
    vr = variance_ratio(moves)
    adf = stats.adf(moves.tail(252))
    z = stats.rolling_z(lv, z_window, min_periods=min(60, z_window)).iloc[-1] if len(lv) else np.nan
    zs = stats.seasonal_z(lv).iloc[-1] if seasonal and len(lv) else np.nan
    hl = stats.half_life(lv.tail(z_window), lskip) if level is not None else stats.half_life(recent, skip)
    chg = stats.clean_changes(s, skip)
    rv = stats.realized_vol(s, 20, kind="diff", skip=skip)
    rv_pct = stats.percentile_rank(rv.dropna(), 252).iloc[-1] if rv.notna().sum() > 30 else np.nan
    lo, hi = lrecent.min(), lrecent.max()
    out = {
        "z_1y": z, "z_window": z_window, "z_seasonal": zs,
        "pct_1y": stats.percentile_rank(lv, z_window).iloc[-1] if len(lv) else np.nan,
        "low_1y": lo, "high_1y": hi, "mean_1y": lrecent.mean(),
        "half_life": hl, "adf_p": adf["pvalue"], "vr": vr["vr"], "vr_p": vr["pvalue"], "hurst": hurst(moves),
        "ou": ou, "rv_20": rv.iloc[-1], "rv_pct": rv_pct,
        "roll_days_1y": int(np.isin(recent.index, skip).sum()) if skip is not None else 0,
        "regime": current_regime(chg), "anomaly": current_anomaly(chg),
    }
    out["state"] = classify(_f(z), _f(zs), _f(adf["pvalue"]), _f(hl), _f(vr["vr"]))
    return out


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None
