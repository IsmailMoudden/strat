"""Causal time-series statistics: a value at date t depends only on data up to and including t.

Scalar tests (``half_life``, ``adf``, ``engle_granger``) summarise the whole sample passed in; to use them
as of date t, pass only data up to t. Windows are counted in observations unless stated otherwise.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller, coint


def _z(x: pd.Series | float, mean: pd.Series | float, std: pd.Series) -> pd.Series:
    scale = np.maximum(np.abs(mean), 1.0) * 1e-10  # treat floating-point noise on flat windows as zero
    return (x - mean) / std.where(std > scale)


def rolling_z(s: pd.Series, window: int, min_periods: int | None = None) -> pd.Series:
    """Z-score of each value against the trailing ``window`` observations (current one included). Needs
    ``min_periods`` observations (default half the window); flat windows give NaN."""
    r = s.rolling(window, min_periods=min_periods or max(2, window // 2))
    return _z(s, r.mean(), r.std(ddof=0))


def seasonal_z(
    s: pd.Series, years: int = 5, halfwidth_days: int = 14, min_obs: int = 20, min_years: int = 3
) -> pd.Series:
    """Z-score against the same calendar window (+/- ``halfwidth_days``) in each of the previous ``years``
    years. Only strictly past data enters the reference set. NaN unless the set has at least ``min_obs``
    values drawn from at least ``min_years`` (capped at ``years``) different years."""
    if not 0 <= halfwidth_days < 182:
        raise ValueError("halfwidth_days must be in [0, 182)")
    clean = s.dropna().sort_index()
    dates, values = clean.index, clean.to_numpy(dtype=float)
    width = pd.Timedelta(days=halfwidth_days)
    bounds = []
    for k in range(1, years + 1):
        centre = dates - pd.DateOffset(years=k)
        bounds.append((dates.searchsorted(centre - width, "left"), dates.searchsorted(centre + width, "right")))
    mean, std = np.full(len(clean), np.nan), np.full(len(clean), np.nan)
    for i in range(len(clean)):
        parts = [values[lo[i]:hi[i]] for lo, hi in bounds if hi[i] > lo[i]]
        if len(parts) < min(min_years, years):
            continue
        ref = np.concatenate(parts)
        if len(ref) >= min_obs:
            mean[i], std[i] = ref.mean(), ref.std()
    z = _z(clean, pd.Series(mean, index=dates), pd.Series(std, index=dates))
    return z.reindex(s.index)


def percentile_rank(s: pd.Series, window: int, min_periods: int | None = None) -> pd.Series:
    """Percentile (0-100) of each value within the trailing ``window`` observations, current one included;
    100 means it is the window maximum."""
    r = s.rolling(window, min_periods=min_periods or max(2, window // 2))
    return 100.0 * r.rank(pct=True)


def ar1_pairs(s: pd.Series, skip=None) -> tuple[np.ndarray, np.ndarray]:
    """(x_{t-1}, x_t) pairs of a series, leaving out every pair whose date t is in ``skip`` (e.g. the roll
    days of a continuous futures series, where the change is a switch of contract, not a market move)."""
    c = s.dropna()
    x = c.to_numpy(dtype=float)
    lag, cur = x[:-1], x[1:]
    if skip is not None and len(skip) and len(x) > 1:
        keep = ~c.index[1:].isin(skip)
        lag, cur = lag[keep], cur[keep]
    return lag, cur


def level_gaps(level: pd.Series, full_index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Dates of ``level`` (a subset of ``full_index``) whose previous observation is not the previous date
    of ``full_index``."""
    lv = level.dropna()
    if len(lv) < 2:
        return pd.DatetimeIndex([])
    full = pd.DatetimeIndex(full_index).union(lv.index)
    prev_full = pd.Series(full[:-1], index=full[1:])
    prev_lv = pd.Series(lv.index[:-1], index=lv.index[1:])
    expected = prev_full.reindex(prev_lv.index)
    return pd.DatetimeIndex(prev_lv.index[(prev_lv.values != expected.values)])


def clean_changes(s: pd.Series, skip=None) -> pd.Series:
    """Daily changes with the dates in ``skip`` set to NaN."""
    d = s.diff()
    if skip is not None and len(skip):
        d[d.index.isin(skip)] = np.nan
    return d


def spliced(s: pd.Series, skip=None) -> pd.Series:
    """The series rebuilt from its changes with the ``skip`` dates' changes set to zero, ending at today's
    actual value. Its increments are market moves only; its old levels drift away from the quoted ones, so
    use it for increment-based statistics (variance ratio, Hurst, unit-root tests), not for level z-scores."""
    c = s.dropna()
    if skip is None or not len(skip) or c.empty:
        return c
    d = c.diff().fillna(0.0)
    d[d.index.isin(skip)] = 0.0
    adj = d.cumsum()
    return adj - adj.iloc[-1] + c.iloc[-1]


def half_life(s: pd.Series, skip=None) -> float:
    """Ornstein-Uhlenbeck half-life, in observations, from the AR(1) regression
    ``x_t = a + phi * x_{t-1} + e`` (pairs ending on a ``skip`` date left out). Returns ``inf`` when
    ``phi >= 1`` (no mean reversion), 0 when ``phi <= 0`` and NaN with fewer than 20 observations or a
    constant series."""
    lag, cur = ar1_pairs(s, skip)
    if len(cur) < 19 or np.ptp(np.concatenate([lag, cur])) == 0:
        return float("nan")
    lag, cur = lag - lag.mean(), cur - cur.mean()
    denom = float(lag @ lag)
    if denom == 0:
        return float("nan")
    phi = float(lag @ cur) / denom
    if phi >= 1:
        return float("inf")
    if phi <= 0:
        return 0.0
    return float(-np.log(2) / np.log(phi))


def adf(s: pd.Series) -> dict:
    """Augmented Dickey-Fuller unit-root test (constant, AIC lag choice). Returns ``stat``, ``pvalue``,
    ``used_lag``, ``nobs`` and ``critical_values``; NaNs when the sample is too short or constant."""
    x = s.dropna().to_numpy(dtype=float)
    if len(x) < 20 or np.ptp(x) == 0:
        return {"stat": np.nan, "pvalue": np.nan, "used_lag": 0, "nobs": len(x), "critical_values": {}}
    with warnings.catch_warnings():
        # statsmodels >= 0.15 announces a new return type; the tuple form is valid on 0.14 and 0.15.
        warnings.filterwarnings("ignore", category=FutureWarning, module=__name__)
        res = adfuller(x, regression="c", autolag="AIC")
    return {
        "stat": float(res[0]),
        "pvalue": float(res[1]),
        "used_lag": int(res[2]),
        "nobs": int(res[3]),
        "critical_values": {k: float(v) for k, v in res[4].items()},
    }


def engle_granger(y: pd.Series, x: pd.Series) -> dict:
    """Engle-Granger cointegration test of ``y`` on ``x`` over their common dates. ``hedge_ratio`` and
    ``intercept`` come from the OLS fit ``y = intercept + hedge_ratio * x``; the fit is in-sample."""
    a = pd.concat([y, x], axis=1, join="inner").dropna().to_numpy(dtype=float)
    if len(a) < 20 or np.ptp(a[:, 0]) == 0 or np.ptp(a[:, 1]) == 0:
        return {"stat": np.nan, "pvalue": np.nan, "hedge_ratio": np.nan, "intercept": np.nan,
                "nobs": len(a), "critical_values": {}}
    stat, pvalue, crit = coint(a[:, 0], a[:, 1], trend="c", autolag="aic")[:3]
    slope, intercept = np.polyfit(a[:, 1], a[:, 0], 1)
    return {
        "stat": float(stat),
        "pvalue": float(pvalue),
        "hedge_ratio": float(slope),
        "intercept": float(intercept),
        "nobs": len(a),
        "critical_values": dict(zip(["1%", "5%", "10%"], map(float, crit), strict=True)),
    }


def rolling_corr(a: pd.Series, b: pd.Series, window: int, min_periods: int | None = None) -> pd.Series:
    """Trailing correlation of two series on their common dates. Pass changes or returns, not price levels."""
    f = pd.concat([a, b], axis=1, join="inner")
    return f.iloc[:, 0].rolling(window, min_periods=min_periods or max(2, window // 2)).corr(f.iloc[:, 1])


def realized_vol(s: pd.Series, window: int, annualize: int = 252, kind: str = "log", skip=None) -> pd.Series:
    """Trailing annualised volatility of a price series: ``kind="log"`` uses log returns (decimal vol, NaN
    around non-positive prices), ``kind="diff"`` uses absolute changes (price units, for spreads that can
    be negative). Changes on ``skip`` dates (roll days) are left out. Needs 80% of the window."""
    if kind == "log":
        changes = np.log(s.where(s > 0)).diff()
    elif kind == "diff":
        changes = s.diff()
    else:
        raise ValueError(f"kind must be 'log' or 'diff', got {kind!r}")
    if skip is not None and len(skip):
        changes[changes.index.isin(skip)] = np.nan
    r = changes.rolling(window, min_periods=max(2, int(np.ceil(0.8 * window))))
    return r.std() * np.sqrt(annualize)
