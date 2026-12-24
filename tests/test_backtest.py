import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from energylab.backtest import (
    ConstantVolModel,
    RealizedVolModel,
    StructureTemplate,
    TemplateLeg,
    VolModel,
    backtest_signal,
    backtest_structure,
    summary,
    trade_stats,
)
from energylab.instruments import Leg, MarketSnapshot, Trade


def series(values, start="2020-01-01"):
    return pd.Series(np.asarray(values, dtype=float), index=pd.bdate_range(start, periods=len(values)))


def random_path(n=600, seed=1):
    return series(70 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.02, n))))


def template(*legs, tenor=30, **kw):
    return StructureTemplate(legs=[TemplateLeg(**leg) for leg in legs], tenor_days=tenor, **kw)


CALL = {"kind": "call", "moneyness": 1.0, "quantity": 1}
FUT = {"kind": "future", "quantity": 2}


def test_flat_path_zero_vol_atm_call_is_free_and_flat():
    res = backtest_structure(template(CALL), series([80] * 200), ConstantVolModel(0.0), multiplier=1000)
    assert len(res.trades) > 3
    assert np.allclose(res.trades[["entry_value", "pnl", "min_pnl", "max_pnl"]], 0.0)
    assert np.allclose(res.equity, 0.0)


def test_long_future_uptrend_pnl_and_equity():
    px = series(np.arange(50, 250))
    res = backtest_structure(template(FUT, tenor=45, symbol="CL"), px, ConstantVolModel(0.3))
    t = res.trades
    np.testing.assert_allclose(t["pnl"], (t["exit_F"] - t["entry_F"]) * 1000 * 2)
    assert (t["exit_F"] == px.loc[t["exit_date"]].to_numpy()).all()
    assert res.equity.iloc[-1] == pytest.approx(t["pnl"].sum())
    assert (t["exit_date"] <= t["entry_date"] + pd.Timedelta(days=45)).all()
    assert res.stats["max_open_positions"] >= 2  # monthly entries overlap
    assert res.params["skipped_entries"]["incomplete"] >= 1
    assert any("MODEL-PRICED" in a for a in res.assumptions)
    json.dumps(res.to_dict())


def test_hold_days_costs_and_integer_entries():
    px = random_path()
    tpl = template(CALL, {"kind": "put", "moneyness": 0.9, "quantity": -3}, tenor=60)
    kw = dict(entry_every=10, hold_days=14, multiplier=1000)
    free = backtest_structure(tpl, px, ConstantVolModel(0.3), **kw)
    paid = backtest_structure(tpl, px, ConstantVolModel(0.3), cost_per_lot=2.5, **kw)
    np.testing.assert_allclose(free.trades["pnl"] - paid.trades["pnl"], 2 * 4 * 2.5)
    assert paid.equity.iloc[-1] == pytest.approx(paid.trades["pnl"].sum())
    assert set(free.trades["exit_reason"]) == {"hold"}
    assert ((free.trades["exit_date"] - free.trades["entry_date"]).dt.days <= 14).all()
    assert (px.index.get_indexer(free.trades["entry_date"]) % 10 == 0).all()


def test_monthly_entries_and_start_end():
    res = backtest_structure(template(CALL), random_path(), ConstantVolModel(0.3), multiplier=1,
                             start="2020-03-01", end="2020-06-30")
    assert [d.month for d in res.trades["entry_date"]] == [3, 4, 5, 6]
    assert res.trades["entry_date"].iloc[0] == pd.Timestamp("2020-03-02")


def test_call_spread_bounded_on_random_path():
    px = random_path(1500, seed=7)
    tpl = template(CALL, {"kind": "call", "moneyness": 1.1, "quantity": -1}, tenor=45)
    res = backtest_structure(tpl, px, RealizedVolModel(px), multiplier=1000)
    t = res.trades
    width = 0.1 * t["entry_F"] * 1000
    premium = t["entry_value"]
    assert len(t) > 30
    assert (t["pnl"] <= width - premium + 1e-6).all()
    assert (t["pnl"] >= -premium - 1e-6).all()
    assert res.params["skipped_entries"]["no_vol"] >= 1  # warm-up entries have no realized vol
    expected = (np.minimum(np.maximum(t["exit_F"] - t["entry_F"], 0), 0.1 * t["entry_F"])) * 1000
    np.testing.assert_allclose(t["exit_value"], expected, atol=1e-8)


def test_no_trades_and_non_positive_prices():
    res = backtest_structure(template(CALL, tenor=500), series([70] * 30), ConstantVolModel(0.3), multiplier=1)
    assert res.trades.empty and res.equity.empty and res.stats["n"] == 0
    px = random_path(120)
    px.iloc[0] = -37.0
    res = backtest_structure(template(CALL), px, RealizedVolModel(px), multiplier=1)
    assert res.params["skipped_entries"]["non_positive_price"] == 1
    assert np.isfinite(res.trades["pnl"]).all()


def test_realized_vol_has_no_look_ahead():
    px = random_path()
    cut = px.index[400]
    perturbed = px.copy()
    perturbed.loc[perturbed.index > cut] *= np.linspace(1, 5, (px.index > cut).sum())
    a, b = RealizedVolModel(px), RealizedVolModel(perturbed)
    assert isinstance(a, VolModel)
    for d in px.index[30:401:37].append(pd.DatetimeIndex([cut])):
        assert a.vol(d.date(), 70, 80, 0.25) == b.vol(d.date(), 70, 80, 0.25)
    assert a.atm(px.index[-1]) != b.atm(px.index[-1])
    assert np.isnan(a.atm(px.index[5]))


def test_smile_shape_and_floor():
    model = RealizedVolModel(random_path())
    d, T = dt.date(2021, 6, 1), 0.25
    atm = model.atm(d)
    k = np.log(0.9) / np.sqrt(T)
    assert model.vol(d, 100, 100, T) == pytest.approx(atm)
    assert model.vol(d, 100, 90, T) == pytest.approx(atm * (1 - 0.1 * k + 0.25 * k**2))
    assert model.vol(d, 100, 90, T) > model.vol(d, 100, 100 / 0.9, T)
    assert RealizedVolModel(series([70] * 100)).vol(d, 70, 70, T) == 0.05


def test_from_trade_moneyness_months_and_tenor():
    trade = Trade(name="diag", legs=[
        Leg(kind="call", contract="CLH27", quantity=2, strike=88),
        Leg(kind="put", contract="CLK27", quantity=-1, strike=63),
        Leg(kind="future", contract="CLH27", quantity=-1),
    ])
    snap = MarketSnapshot(asof=dt.date(2026, 12, 1), forwards={"CLH27": 80.0, "CLK27": 70.0})
    tpl = StructureTemplate.from_trade(trade, snap)
    assert [leg.moneyness for leg in tpl.legs] == [pytest.approx(1.1), pytest.approx(0.9), None]
    assert [leg.months_ahead for leg in tpl.legs] == [0, 2, 0]
    assert tpl.tenor_days == (trade.legs[0].expiry - snap.asof).days
    assert tpl.symbol == "CL"
    assert tpl.leg_days(tpl.legs[1]) == tpl.tenor_days + 60
    res = backtest_structure(tpl, random_path(), ConstantVolModel(0.3))
    assert any("WARNING" in a for a in res.assumptions)
    assert res.params["multiplier"] == 1000
    with pytest.raises(ValueError):
        StructureTemplate.from_trade(trade, MarketSnapshot(asof=snap.asof, forwards={"CLH27": 80.0}))


def test_signal_applies_lag():
    px = series([10, 20, 23, 28, 28])
    pos = pd.Series(0.0, index=px.index)
    pos.iloc[1] = 1.0  # decided on the close that jumped +10
    daily = backtest_signal(px, pos, multiplier=100).equity.diff().fillna(0)
    assert daily.tolist() == [0, 0, 300, 0, 0]
    daily = backtest_signal(px, pos, lag=2, multiplier=100).equity.diff().fillna(0)
    assert daily.tolist() == [0, 0, 0, 500, 0]
    with pytest.raises(ValueError):
        backtest_signal(px, pos, lag=0)


def test_signal_costs_are_turnover_times_cost():
    px = random_path(300)
    spread = px - px.mean()  # negative levels are fine
    rng = np.random.default_rng(3)
    pos = pd.Series(rng.choice([-2.0, -1.0, 0.0, 1.0], size=300), index=px.index)
    free, paid = backtest_signal(spread, pos), backtest_signal(spread, pos, cost=0.7)
    held = pos.shift(1).fillna(0)
    turnover = held.diff().abs().fillna(held.abs()).sum() + abs(held.iloc[-1])
    assert paid.stats["turnover"] == pytest.approx(turnover)
    assert free.stats["total"] - paid.stats["total"] == pytest.approx(0.7 * turnover)
    for res in (free, paid):
        assert res.trades["pnl"].sum() == pytest.approx(res.stats["total"])
    json.dumps(paid.to_dict())


def test_summary_known_series():
    s = summary(pd.Series([10, -5, -10, 20, 0]), periods_per_year=252)
    assert s["total"] == 15 and s["n"] == 5
    assert s["max_drawdown"] == -15
    assert s["hit_rate"] == 0.5
    assert s["profit_factor"] == 2.0
    assert s["sharpe"] == pytest.approx(3 / np.std([10, -5, -10, 20, 0], ddof=1) * np.sqrt(252))
    assert s["ES95"] == -10 and s["VaR95"] == pytest.approx(-9)
    assert summary(pd.Series([-4.0]))["max_drawdown"] == -4
    assert summary(pd.Series([1.0, 1.0]))["sharpe"] is None
    json.dumps([s, summary(pd.Series(dtype=float))])


def test_trade_stats():
    t = trade_stats(pd.DataFrame({"pnl": [100.0, -50.0, 200.0, -150.0]}))
    assert t["hit_rate"] == 0.5
    assert (t["avg_win"], t["avg_loss"], t["worst"], t["best"], t["p50"]) == (150, -100, -150, 200, 25)
    json.dumps([t, trade_stats(pd.DataFrame(columns=["pnl"]))])
