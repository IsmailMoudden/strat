"""Offline tests for the monitor model readouts."""
import numpy as np
import pandas as pd

from energylab.monitor import models


def _ou(n=1500, phi=0.9, mu=5.0, sd=1.0, seed=0):
    rng = np.random.default_rng(seed)
    x = np.empty(n)
    x[0] = mu
    for t in range(1, n):
        x[t] = mu + phi * (x[t - 1] - mu) + sd * rng.standard_normal()
    return pd.Series(x, index=pd.bdate_range("2019-01-01", periods=n))


def _rw(n=1500, seed=1):
    rng = np.random.default_rng(seed)
    return pd.Series(np.cumsum(rng.standard_normal(n)) + 50, index=pd.bdate_range("2019-01-01", periods=n))


def test_ou_fit_recovers_parameters():
    fit = models.ou_fit(_ou(), window=1400)
    assert abs(fit["phi"] - 0.9) < 0.03
    assert abs(fit["mu"] - 5.0) < 0.5
    assert abs(fit["half_life"] - np.log(2) / -np.log(0.9)) < 2
    path = models.ou_path(_ou(), steps=30)
    assert len(path["mean"]) == 30 and all(lo <= m <= hi for lo, m, hi in zip(path["lower"], path["mean"], path["upper"], strict=True))


def test_variance_ratio_and_hurst_separate_reverting_from_random_walk():
    vr_ou, vr_rw = models.variance_ratio(_ou()), models.variance_ratio(_rw())
    assert vr_ou["vr"] < 0.8 and vr_ou["pvalue"] < 0.05
    assert 0.8 < vr_rw["vr"] < 1.2 and vr_rw["pvalue"] > 0.1
    assert models.hurst(_ou()) < models.hurst(_rw())


def test_kalman_tracks_a_moving_beta():
    rng = np.random.default_rng(2)
    n = 1200
    idx = pd.bdate_range("2020-01-01", periods=n)
    x = pd.Series(60 + np.cumsum(rng.standard_normal(n)), index=idx)
    beta = np.where(np.arange(n) < n // 2, 1.0, 1.5)
    y = pd.Series(beta * x.to_numpy() + 0.2 * rng.standard_normal(n), index=idx)
    k = models.kalman_hedge(y, x, delta=1e-3)
    assert abs(k["beta"].iloc[n // 2 - 5] - 1.0) < 0.1
    assert abs(k["beta"].iloc[-1] - 1.5) < 0.1


def test_kalman_is_causal():
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2020-01-01", periods=400)
    x = pd.Series(50 + np.cumsum(rng.standard_normal(400)), index=idx)
    y = 1.2 * x + rng.standard_normal(400)
    full = models.kalman_hedge(y, x)
    part = models.kalman_hedge(y.iloc[:300], x.iloc[:300])
    pd.testing.assert_series_equal(full["beta"].iloc[:300], part["beta"])


def test_seasonal_range_and_scorecard():
    s = _ou(n=2000)
    seas = models.seasonal_range(s)
    assert len(seas["min"]) == 365 and len(seas["years"]) >= 4
    assert all(a is None or b is None or a <= b for a, b in zip(seas["min"], seas["max"], strict=True))
    card = models.scorecard(s)
    assert card["state"]["behaviour"] == "mean-reverting"
    assert card["regime"]["state"] in (0, 1, 2)
    assert len(card["anomaly"]) == 5


def test_classify_levels():
    assert models.classify(3.2, None, 0.01, 5, 0.7)["level"] == "extreme"
    assert models.classify(-2.1, 0.5, 0.5, 200, 1.1) == {"level": "stretched", "side": "cheap", "behaviour": "persistent", "priority": 2.1}
    assert models.classify(0.3, 0.2, None, None, None)["level"] == "normal"
