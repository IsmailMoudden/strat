import numpy as np
import pandas as pd
import pytest

from energylab import evaluation as ev
from energylab import rolled
from energylab.data.eia_futures import parse_daily


def trading_days(start, end, holidays=()):
    idx = pd.bdate_range(start, end)
    return idx[~idx.isin(pd.DatetimeIndex(holidays))]


def test_cl_expiry_uses_the_trading_calendar():
    # CLH23: the 25th of February 2023 is a Saturday and Presidents' Day (20th) is a holiday:
    # last trading day before the 25th is Fri 24th, three trading days earlier is Tue 21st (the real expiry).
    idx = trading_days("2023-01-02", "2023-03-31", holidays=["2023-01-16", "2023-02-20"])
    pos = rolled._trading_expiry(idx, "CL", 2023, 3)
    assert idx[pos] == pd.Timestamp("2023-02-21")
    # RB/HO: last trading day of the prior month
    assert idx[rolled._trading_expiry(idx, "RB", 2023, 3)] == pd.Timestamp("2023-02-28")


def synthetic_settlements(symbol, idx):
    """Every contract has a constant price (60 + its delivery month index / 10): a steep contango curve and no
    price moves, so any non-zero return can only come from a roll gap."""
    exp_pos = {}
    for y in range(idx[0].year, idx[-1].year + 2):
        for m in range(1, 13):
            p = rolled._trading_expiry(idx, symbol, y, m)
            if p is not None:
                exp_pos[y * 12 + m - 1] = p
    months = sorted(exp_pos)
    rows = []
    for i in range(len(idx)):
        front = next((m for m in months if exp_pos[m] >= i), months[-1] + 1)
        rows.append([60 + (front + k - 24000) / 10 for k in range(4)])
    return pd.DataFrame(rows, index=idx, columns=["c1", "c2", "c3", "c4"])


@pytest.mark.parametrize("symbol", ["CL", "RB"])
def test_rolled_returns_carry_no_roll_gap(monkeypatch, symbol):
    idx = trading_days("2021-01-04", "2022-12-30", holidays=["2021-07-05", "2021-11-25", "2022-05-30"])
    df = synthetic_settlements(symbol, idx)
    monkeypatch.setattr(rolled.eia_futures, "settlements", lambda s: df)
    out = rolled._eia_rolled(symbol, roll_before=5)
    assert out["ret"].iloc[1:].abs().max() == pytest.approx(0.0, abs=1e-12)
    assert out["clean"].iloc[1:].all()
    # the position moves to contract 2 before expiry: on an expiry day it already holds the next month
    shifts = rolled.shift_days(df, symbol)
    last_days = [idx[idx.get_loc(d) - 1] for d in shifts]
    assert (out.loc[last_days, "held"] == out.loc[last_days, "front"] + 1).all()
    # whereas the naive rank-1 series jumps on every shift day
    assert (df["c1"].pct_change().loc[shifts].abs() > 0).all()


def test_parse_daily_reads_week_rows():
    body = ("<tr><td class='B6'>&nbsp;&nbsp;2005 Dec-26 to Dec-30</td><td class='B3'></td><td>1.573</td>"
            "<td>1.621</td><td>1.682</td><td>1.740</td></tr>"
            "<tr><td>&nbsp;&nbsp;2007 Dec-31 to Jan- 4</td><td>2.5</td><td></td><td>2.6</td><td></td><td></td></tr>")
    s = parse_daily(body, "x")
    assert s.loc["2005-12-27"] == 1.573 and "2005-12-26" not in s.index.strftime("%Y-%m-%d")
    assert s.loc["2007-12-31"] == 2.5 and s.loc["2008-01-02"] == 2.6


def test_realized_vol_windows():
    r = pd.Series([0.01, -0.01] * 30, index=pd.bdate_range("2020-01-01", periods=60))
    rv = rolled.realized_vol(r, 10)
    assert rv.iloc[9] == pytest.approx(0.01 * np.sqrt(252))
    assert rv.iloc[:9].isna().all()
    fwd = rolled.forward_realized_vol(r, 10)
    assert fwd.iloc[0] == pytest.approx(rv.iloc[10])


def test_walk_forward_is_causal():
    rng = np.random.default_rng(0)
    idx = pd.bdate_range("2010-01-01", periods=1200)
    x = pd.DataFrame({"x": rng.normal(size=1200)}, index=idx)
    y = 2 * x["x"].shift(-5) + rng.normal(scale=0.1, size=1200)
    a = ev.walk_forward_ols(x, y, horizon=5, min_train=300, refit_every=20)
    y2 = y.copy()
    y2.iloc[900:] += 100  # change the future
    b = ev.walk_forward_ols(x, y2, horizon=5, min_train=300, refit_every=20)
    pd.testing.assert_series_equal(a.iloc[:905], b.iloc[:905])


def test_holm_and_oos_r2():
    assert ev.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    y = pd.Series([1.0, 2.0, 3.0])
    assert ev.oos_r2(y, y, y * 0) == 1.0
    t = ev.mean_test(np.r_[np.ones(50), np.ones(50) * 3])
    assert t["mean"] == 2.0 and t["t"] > 10


def test_ai_gpr_parse():
    from energylab.data.gpr import parse_csv
    df = parse_csv("Date,GPR_OIL,GPR_OIL_THREATS\n2026-11-29,250.36,97.27\n2026-11-30,595.9,740.89\n")
    assert df.loc["2026-11-30", "GPR_OIL_THREATS"] == 740.89 and df.index.name == "date"


def test_25_delta_strikes():
    from research.short_vol_wings import check_strikes
    check_strikes()


def test_implied_index_vol_model():
    import datetime as dt

    from energylab.backtest import ImpliedIndexVolModel

    ovx = pd.Series([30.0, 40.0], index=pd.to_datetime(["2024-01-02", "2024-01-03"]))
    m = ImpliedIndexVolModel(ovx, atm_adjust=0.02, skew=0.0, curvature=0.0)
    assert m.atm(dt.date(2024, 1, 2)) == pytest.approx(0.28)
    assert m.atm(dt.date(2024, 1, 5)) == pytest.approx(0.38)      # last print carried over a weekend
    assert np.isnan(m.atm(dt.date(2024, 1, 1)))                     # before the index starts
    assert np.isnan(m.atm(dt.date(2024, 2, 1)))                     # stale index
