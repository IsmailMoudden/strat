import numpy as np
import pandas as pd
import pytest

from energylab import monitor as m


def _dates(n, start="2015-01-01"):
    return pd.bdate_range(start, periods=n, name="date")


def _ar1(n, phi, seed=0, sigma=1.0):
    e = np.random.default_rng(seed).normal(0, sigma, n)
    x = np.zeros(n)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]
    return pd.Series(x, index=_dates(n))


def test_spread_formulas_hand_computed():
    px = pd.DataFrame(
        {"CL": [70.0], "BZ": [74.5], "HO": [2.5], "RB": [2.0], "NG": [3.0], "TTF": [34.12142],
         "CL1": [70.0], "CL2": [69.25], "NG1": [3.0], "NG2": [3.2]}, index=_dates(1))
    out = m.compute(px, pd.Series([1.10], index=_dates(1)))
    row = out.iloc[0]
    assert row["crack_321"] == pytest.approx((2 * 2.0 * 42 + 2.5 * 42 - 3 * 70) / 3)  # 21.0
    assert row["ho_crack"] == pytest.approx(35.0)
    assert row["rb_crack"] == pytest.approx(14.0)
    assert row["brent_wti"] == pytest.approx(4.5)
    assert row["cl_m1m2"] == pytest.approx(0.75)
    assert row["ng_m1m2"] == pytest.approx(-0.2)
    assert row["ttf_hh"] == pytest.approx(10.0 * 1.10 - 3.0)
    assert list(out.columns) == list(m.SPREADS)


def test_compute_skips_missing_inputs_and_limits_fill():
    idx = _dates(10)
    cl = pd.Series(70.0, index=idx)
    bz = pd.Series(75.0, index=idx)
    bz.iloc[2:9] = np.nan
    out = m.compute(pd.DataFrame({"CL": cl, "BZ": bz, "TTF": 30.0, "NG": 3.0}))
    assert "ttf_hh" not in out and "ttf_brent" not in out  # no fx -> no EUR legs
    assert set(out.columns) == {"brent_wti", "ng_wti"}
    # idx[1] is a Friday: carried to Monday (3 calendar days) but not to Tuesday
    assert idx[2] - idx[1] == pd.Timedelta(days=3)
    bw = out["brent_wti"].dropna()
    assert idx[2] in bw.index and idx[3] not in bw.index and idx[9] in bw.index
    assert m.compute(pd.DataFrame({"HO": cl})).empty


def test_seasonal_z_uses_only_past_and_matches_reference():
    s = pd.Series(np.random.default_rng(1).normal(size=2000), index=_dates(2000))
    a = m.seasonal_z(s)
    changed = s.copy()
    changed.iloc[1501:] = changed.iloc[1501:] * 30 + 100
    b = m.seasonal_z(changed)
    np.testing.assert_allclose(a.iloc[:1501], b.iloc[:1501], equal_nan=True)
    assert a.iloc[:500].isna().all() and a.iloc[1500:].notna().all()
    t = s.index[-1]
    ref = pd.concat([s[t - pd.DateOffset(years=k) - pd.Timedelta(days=14):
                       t - pd.DateOffset(years=k) + pd.Timedelta(days=14)] for k in range(1, 6)])
    assert a.iloc[-1] == pytest.approx((s.iloc[-1] - ref.mean()) / ref.std(ddof=0))


def test_rolling_statistics_are_causal():
    s = _ar1(400, 0.9) + 100
    changed = s.copy()
    changed.iloc[301:] *= 3
    for fn in (lambda x: m.rolling_z(x, 60), lambda x: m.percentile_rank(x, 60),
               lambda x: m.realized_vol(x, 20), lambda x: m.realized_vol(x, 20, kind="diff"),
               lambda x: m.rolling_corr(x, x.shift(1), 60)):
        np.testing.assert_allclose(fn(s).iloc[:301], fn(changed).iloc[:301], equal_nan=True)


def test_half_life_adf_and_cointegration():
    phi = 0.9
    x = _ar1(5000, phi, seed=2)
    assert m.half_life(x) == pytest.approx(-np.log(2) / np.log(phi), rel=0.15)
    assert m.adf(x)["pvalue"] < 0.01
    walk = x.copy()
    walk[:] = np.cumsum(np.random.default_rng(3).normal(size=len(x)))
    assert m.half_life(walk) > 100
    eg = m.engle_granger(2 * walk + 5 + x, walk)
    assert eg["hedge_ratio"] == pytest.approx(2.0, abs=0.05) and eg["pvalue"] < 0.01
    assert np.isnan(m.adf(x.iloc[:5])["pvalue"])


def test_flags_fire_on_spike_not_on_white_noise():
    noise = pd.Series(np.random.default_rng(4).normal(20, 1, 1500), index=_dates(1500))
    noise.iloc[-1] = 20.0
    quiet = m.scan(noise.to_frame("crack_321"))
    assert not [f for f in quiet if f.severity != "info"]
    spiked = noise.copy()
    spiked.iloc[-1] = 30.0
    flags = m.scan(spiked.to_frame("crack_321"))
    by_metric = {f.metric: f for f in flags}
    assert {"rolling_z", "seasonal_z", "percentile", "daily_move"} <= set(by_metric)
    assert "half_life" not in by_metric  # the "has been mean-reverting" flag was retired
    assert by_metric["rolling_z"].severity == "alert"
    assert flags[0].severity == "alert"
    assert "3-2-1 crack" in by_metric["rolling_z"].message
    assert by_metric["rolling_z"].date == spiked.index[-1].date()


def test_flags_vol_regime_config_and_empty():
    e = np.random.default_rng(5).normal(0, 0.2, 600)
    e[-20:] *= 4
    s = pd.Series(10 + e, index=_dates(600)).to_frame("x")
    assert "vol_regime" in {f.metric for f in m.scan(s)}
    assert "vol_regime" not in {f.metric for f in m.scan(s, {"vol_ratio": 100})}
    with pytest.raises(KeyError):
        m.scan(s, {"typo": 1})
    assert m.scan(pd.DataFrame({"x": [np.nan, np.nan]}, index=_dates(2))) == []


def _two_regime_returns():
    rng = np.random.default_rng(6)
    truth = (np.arange(1500) // 150) % 2
    return pd.Series(rng.normal(0, np.where(truth == 1, 0.04, 0.008)), index=_dates(1500)), truth


def test_regimes_recovers_two_vol_states_and_is_causal():
    r, truth = _two_regime_returns()
    a = m.regimes(r, n_states=2, train_window=600)
    known = a["state"].notna().to_numpy()
    assert known.sum() > 1100 and not known[:250].any()
    accuracy = (a["state"][known].astype(int).to_numpy() == truth[known]).mean()
    assert accuracy > 0.8
    np.testing.assert_allclose(a[["p0", "p1"]][known].sum(axis=1), 1.0)
    changed = r.copy()
    changed.iloc[1001:] *= 5
    b = m.regimes(changed, n_states=2, train_window=600)
    pd.testing.assert_frame_equal(a.iloc[:1001], b.iloc[:1001])


def test_anomalies_scores_outlier_high_and_is_causal():
    rng = np.random.default_rng(7)
    f = pd.DataFrame(rng.normal(size=(700, 2)), index=_dates(700), columns=["a", "b"])
    f.iloc[600] = [8.0, -8.0]
    score = m.anomalies(f, train_window=400)
    assert score.iloc[:250].isna().all()
    assert score.iloc[600] > 0 and score.iloc[600] >= score.quantile(0.99)
    changed = f.copy()
    changed.iloc[501:] *= 10
    np.testing.assert_allclose(score.iloc[:501], m.anomalies(changed, train_window=400).iloc[:501], equal_nan=True)


def _garch_prices(n=1500, seed=8):
    rng = np.random.default_rng(seed)
    var, r = 4e-4, np.zeros(n)
    for i in range(n):
        r[i] = rng.normal(0, np.sqrt(var))
        var = 2e-5 + 0.10 * r[i] ** 2 + 0.85 * var
    return pd.Series(70 * np.exp(np.cumsum(r)), index=_dates(n))


def test_har_forecast_summary_and_causality():
    prices = _garch_prices()
    a = m.har_forecast(prices)
    summary = a.attrs["summary"]
    assert summary["n"] == len(a) - 5 and a["target"].tail(5).isna().all()
    assert all(np.isfinite(v["qlike"]) and v["vol_mae_pp"] > 0 for v in summary["models"].values())
    assert summary["models"]["har"]["qlike"] < summary["models"]["rv22"]["qlike"] + 0.02
    changed = prices.copy()
    changed.iloc[1001:] *= np.linspace(1, 3, len(prices) - 1001)
    b = m.har_forecast(changed)
    cut = prices.index[1000]
    cols = ["har", "rv22", "ewma94"]
    pd.testing.assert_frame_equal(a.loc[:cut, cols], b.loc[:cut, cols])
    r = np.log(prices).diff()
    assert a["target"].iloc[0] == pytest.approx((r.loc[a.index[0]:].iloc[1:6] ** 2).mean())
    assert m.har_forecast(prices.iloc[:100]).empty


def test_roll_days_are_left_out_of_change_based_statistics():
    """A random walk with a big jump every ~21 days that reverts over the next days (a roll artifact):
    without skipping, the series looks strongly mean-reverting and very volatile; with the roll days
    skipped, the change-based readouts match the clean walk."""
    from energylab.monitor import models

    rng = np.random.default_rng(3)
    n = 1500
    idx = pd.bdate_range("2019-01-01", periods=n)
    walk = np.cumsum(rng.standard_normal(n) * 0.2)
    rolls = idx[25::21]
    jump = pd.Series(0.0, index=idx)
    jump[rolls] = rng.choice([-3.0, 3.0], len(rolls))
    art = jump.ewm(halflife=3, adjust=False).mean() * 3
    s = pd.Series(walk, index=idx) + art
    base = models.scorecard(pd.Series(walk, index=idx))
    raw = models.scorecard(s)
    clean = models.scorecard(s, skip=rolls)
    assert raw["rv_20"] > 1.5 * base["rv_20"]
    assert clean["rv_20"] < raw["rv_20"]
    assert m.stats.half_life(s.tail(252), rolls) > m.stats.half_life(s.tail(252))
    # level readouts keep the quoted series
    assert clean["z_1y"] == raw["z_1y"]
    assert clean["roll_days_1y"] > 5
    sp = m.stats.spliced(s, rolls)
    assert abs(sp.iloc[-1] - s.iloc[-1]) < 1e-12


def test_flag_on_a_roll_day_is_info_not_alert():
    idx = pd.bdate_range("2023-01-01", periods=400)
    rng = np.random.default_rng(1)
    s = pd.Series(np.cumsum(rng.standard_normal(400) * 0.1), index=idx)
    s.iloc[-1] += 5.0  # huge move on the last day
    df = pd.DataFrame({"crack_321": s})
    assert any(f.metric == "daily_move" for f in m.scan(df))
    flagged = m.scan(df, skip={"crack_321": idx[-1:]})
    assert not any(f.metric == "daily_move" for f in flagged)
    assert any(f.metric == "roll_day" and f.severity == "info" for f in flagged)


def test_comparable_days_and_offsets():
    from energylab import edge

    idx = pd.bdate_range("2026-11-02", "2026-12-31")
    ok, off = edge.comparable_days(idx, ["RB", "HO", "CL"])
    assert off == {"RB": 0, "HO": 0, "CL": 0}
    # late December: WTI has rolled to February, RBOB and ULSD are still January
    assert not ok[pd.Timestamp("2026-12-24")] and ok[pd.Timestamp("2026-12-10")]
    ok, off = edge.comparable_days(idx, ["HO", "BZ"])
    assert off == {"HO": 0, "BZ": 1} and ok.all()  # Brent's front is always one month ahead of ULSD's


def test_ou_fit_refuses_near_unit_root():
    from energylab.monitor import models

    rng = np.random.default_rng(4)
    # a trending series: AR(1) on it gives phi near 1 and an absurd long-run mean
    walk = pd.Series(np.cumsum(0.5 + rng.standard_normal(400)), index=pd.bdate_range("2024-01-01", periods=400))
    fit = models.ou_fit(walk)
    assert not np.isfinite(fit["mu"]) and not np.isfinite(fit["s_score"])
    x = np.zeros(400)
    for t in range(1, 400):
        x[t] = 0.9 * x[t - 1] + rng.standard_normal()
    ok = models.ou_fit(pd.Series(x, index=walk.index))
    assert np.isfinite(ok["mu"]) and 3 < ok["half_life"] < 15
