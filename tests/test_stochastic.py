"""Offline tests of the stochastic models, the sources-of-return screen and calendar spread resolution."""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from energylab import edge
from energylab import stochastic as st
from energylab.monitor import calendar


def _idx(n: int) -> pd.DatetimeIndex:
    return pd.bdate_range(end="2026-12-24", periods=n)


def _garch_returns(n=3000, omega=2e-6, alpha=0.08, beta=0.9, seed=0) -> pd.Series:
    rng = np.random.default_rng(seed)
    h = omega / (1 - alpha - beta)
    r = np.empty(n)
    for t in range(n):
        r[t] = np.sqrt(h) * rng.standard_normal()
        h = omega + alpha * r[t] ** 2 + beta * h
    return pd.Series(r, index=_idx(n))


def test_garch_recovers_persistence_and_wins_aic():
    r = _garch_returns()
    g = st.fit_garch(r)
    assert g["persistence"] == pytest.approx(0.98, abs=0.02)
    assert g["alpha"] == pytest.approx(0.08, abs=0.04)
    gbm = st.fit_gbm(r)
    assert g["aic"] < gbm["aic"]  # clustering is detected
    assert len(g["term"]["avg"]) == 252 and g["term"]["avg"][-1] == pytest.approx(g["long_run_vol"], rel=0.2)


def test_merton_finds_jumps():
    rng = np.random.default_rng(1)
    n = 4000
    x = 0.01 * rng.standard_normal(n)
    jumps = rng.random(n) < 0.02
    x[jumps] += rng.normal(-0.02, 0.06, jumps.sum())
    m = st.fit_merton(pd.Series(x, index=_idx(n)))
    assert m["lambda"] / 252 == pytest.approx(0.02, abs=0.01)
    assert m["daily"]["sigma"] == pytest.approx(0.01, rel=0.15)
    assert 0.3 < m["jump_share"] < 0.9


def test_ou_log_half_life():
    rng = np.random.default_rng(2)
    n, b, th = 3000, np.exp(-np.log(2) / 20), np.log(50)
    x = np.empty(n)
    x[0] = th
    for t in range(1, n):
        x[t] = th + b * (x[t - 1] - th) + 0.02 * rng.standard_normal()
    fit = st.fit_ou_log(pd.Series(np.exp(x), index=_idx(n)), window=None)
    assert fit["half_life"] == pytest.approx(20, rel=0.3)
    assert fit["theta"] == pytest.approx(50, rel=0.05)


def test_simulation_is_martingale_and_levels_consistent():
    r = _garch_returns(seed=3)
    px = pd.Series(80 * np.exp(r.cumsum()), index=r.index)
    a = st.analyse(px)
    for model in ("gbm", "merton", "garch_fhs", "bootstrap"):
        out = st.simulate(model, 80.0, 63, a["fits"], a["returns"], n_paths=6000, levels=[90.0, 70.0])
        assert out["terminal"]["mean"] == pytest.approx(80.0, rel=0.03), model
        for lv in out["levels"]:
            assert lv["p_touch"] >= lv["p_end_beyond"]  # touching is implied by ending beyond
        assert out["bands"]["p5"][-1] < out["bands"]["p50"][-1] < out["bands"]["p95"][-1]
    assert [row["key"] for row in a["ranking"]][0] == "garch"
    assert "markov" not in a["fits"]


def test_curve_fit_recovers_parameters():
    T = np.linspace(0.1, 2.0, 12)
    F = np.exp(st.curve_model(T, np.log(80), 1.2, np.log(65)))
    c = st.fit_schwartz_curve(T.tolist(), F.tolist())
    assert c["kappa"] == pytest.approx(1.2, rel=0.05)
    assert c["long_run"] == pytest.approx(65, rel=0.02)
    assert c["rmse_pct"] < 0.01


def test_vol_horse_race_ranks_garch_on_garch_data():
    out = st.vol_horse_race(_garch_returns(n=3000, seed=4), test_days=1000)
    names = [r["model"] for r in out["rows"]]
    assert set(names) == {"EWMA 0.94", "RV 22d", "GARCH(1,1)", "HAR-RV"}
    assert names.index("GARCH(1,1)") <= names.index("RV 22d")


def test_clean_returns_drops_roll_days():
    idx = pd.bdate_range("2025-01-01", "2026-12-24")
    px = pd.Series(70.0, index=idx)
    full = st.clean_returns(px)
    cleaned = st.clean_returns(px, "CL")
    assert len(full) - len(cleaned) >= 20  # about one roll a month


def test_edge_trend_rule_has_no_lookahead_and_pays_on_trends():
    n = 3000
    rng = np.random.default_rng(5)
    drift = np.repeat([1, -1, 1, -1], n // 4) * 0.002
    px = pd.Series(50 * np.exp(np.cumsum(drift + 0.01 * rng.standard_normal(n))), index=_idx(n))
    rows = {r["source"]: r for r in edge.outright_sources(px, "CL", carry_now=0.05)}
    assert rows["tsmom_12_1"]["sharpe"] > 0.3
    assert rows["carry"]["side"] == "long" and rows["carry"]["signal"] == 0.05
    # truncating the future must not change earlier P&L
    short = {r["source"]: r for r in edge.outright_sources(px.iloc[:-100], "CL", 0.05)}
    assert short["tsmom_12_1"]["equity"].iloc[:-30].equals(rows["tsmom_12_1"]["equity"].iloc[:len(short["tsmom_12_1"]["equity"]) - 30])


def test_spread_mean_reversion_pays_on_ou():
    rng = np.random.default_rng(6)
    n = 3000
    x = np.zeros(n)
    for t in range(1, n):
        x[t] = 0.95 * x[t - 1] + rng.standard_normal()
    o = edge.spread_source(pd.Series(x, index=_idx(n)))
    assert o["mr"]["sharpe"] > 1.0


def test_roll_jumps_do_not_fake_mean_reversion():
    """A random-walk spread plus a jump on every CL/RB roll day that reverts over the next weeks: the
    raw series rewards fading the jumps, the roll-adjusted one has no edge."""
    rng = np.random.default_rng(11)
    n = 3000
    idx = _idx(n)
    rolls = edge.roll_days(idx, ["CL", "RB"])
    assert 20 < len(rolls) < n / 10
    walk = np.cumsum(rng.standard_normal(n) * 0.3)
    jumps = pd.Series(0.0, index=idx)
    jumps[rolls] = rng.choice([-4.0, 4.0], len(rolls))
    decaying = jumps.ewm(halflife=8, adjust=False).mean() * 8  # jump, then fades
    s = pd.Series(walk, index=idx) + decaying
    raw = edge.spread_source(s)["mr"]
    adj = edge.spread_source(s, symbols=("CL", "RB"))["mr"]
    assert raw["sharpe_gross"] > adj["sharpe_gross"] + 0.3
    # the adjusted series ends at today's actual level
    assert abs(edge.roll_adjust(s, ["CL", "RB"]).iloc[-1] - s.iloc[-1]) < 1e-9


def test_costs_and_holm():
    rng = np.random.default_rng(6)
    n = 3000
    x = np.zeros(n)
    for t in range(1, n):
        x[t] = 0.95 * x[t - 1] + rng.standard_normal()
    s = pd.Series(x, index=_idx(n))
    free = edge.spread_source(s)["mr"]
    paid = edge.spread_source(s, unit_cost=0.05)["mr"]
    assert paid["sharpe"] < free["sharpe"] and paid["cost_drag"] > 0 and paid["turnover"] > 0
    assert free["sharpe_h1"] is not None and free["sharpe_h2"] is not None
    rows = [{"t_stat": 5.0, "sharpe": 1.0}, {"t_stat": 2.1, "sharpe": 0.5}, {"t_stat": None}] + [{"t_stat": 0.3, "sharpe": 0.1}] * 20
    edge.holm(rows)
    assert rows[0]["significant"] and not rows[1]["significant"] and rows[1]["p_value"] < 0.05
    assert rows[2]["significant"] is False


def test_calendar_resolution():
    asof = dt.date(2026, 12, 24)
    t = calendar.tickers(asof)
    assert t["ng_hj"] == ["NGH27.NYM", "NGJ27.NYM"]
    assert t["cl_red_dec"] == ["CLZ27.NYM", "CLZ28.NYM"]
    assert t["bz_wti_tenor"][0][2:] == t["bz_wti_tenor"][1][2:]  # same delivery month
    assert t["ho_fn"] == ["HOF28.NYM", "HON28.NYM"]  # Jan27 too close to expiry
    idx = pd.bdate_range(end=pd.Timestamp(asof), periods=300)
    closes = {k: pd.Series(3.0 + 0.1 * i, index=idx) for i, k in enumerate(sorted({x for v in t.values() for x in v}))}
    df, meta = calendar.frame(asof, lambda k: closes[k])
    assert "ng_hj" in df and meta["ng_hj"]["label"].endswith("NGH27-NGJ27")
    assert df["rb_hj"].iloc[-1] == pytest.approx(100 * (closes["RBJ27.NYM"].iloc[-1] - closes["RBH27.NYM"].iloc[-1]))
