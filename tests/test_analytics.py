import datetime as dt
import json

import numpy as np
import pytest

from energylab.analytics import greek_ladder, payoff_at_expiry, scenario_grid, trade_summary, value_trade
from energylab.instruments import Leg, MarketSnapshot, Trade
from energylab.pricing import black76
from energylab.volsurface import FlatSurface

ASOF = dt.date(2026, 6, 1)
F, VOL, MULT = 80.0, 0.35, 1000.0


def snap(**kw):
    base = {"asof": ASOF, "forwards": {"CLZ26": F, "NGZ26": 4.0}, "atm_vols": {"CLZ26": VOL}}
    return MarketSnapshot(**(base | kw))


def opt(kind, strike, qty=1, **kw):
    return Leg(kind=kind, contract="CLZ26", quantity=qty, strike=strike, **kw)


def fut(qty=1, contract="CLZ26", **kw):
    return Leg(kind="future", contract=contract, quantity=qty, **kw)


def premium(kind, strike, vol=VOL):
    leg = opt(kind, strike)
    t = (leg.expiry - ASOF).days / 365
    return float(black76(F, strike, t, vol, 0.04, kind))


def test_value_trade_table_and_long_future_greeks():
    df = value_trade(Trade(legs=[fut(1)]), snap())
    total = df.iloc[-1]
    assert total["leg"] == "TOTAL" and len(df) == 2
    assert total["delta_lots"] == 1
    assert total["delta"] == MULT
    assert total["value"] == 0
    assert total["gamma"] == total["vega"] == total["theta"] == 0


def test_option_value_and_vol_resolution():
    trade = Trade(legs=[opt("call", 85)])
    assert value_trade(trade, snap()).iloc[0]["price"] == pytest.approx(premium("call", 85))
    by_contract = value_trade(trade, snap(), {"CLZ26": FlatSurface(0.5), "CL": FlatSurface(0.6)})
    assert by_contract.iloc[0]["vol"] == 0.5
    by_symbol = value_trade(trade, snap(), {"CL": FlatSurface(0.6)})
    assert by_symbol.iloc[0]["vol"] == 0.6
    fallback = value_trade(trade, snap(), {"NG": FlatSurface(0.9)})
    assert fallback.iloc[0]["vol"] == VOL
    override = value_trade(Trade(legs=[opt("call", 85, vol=0.2)]), snap(), FlatSurface(0.6))
    assert override.iloc[0]["vol"] == 0.2
    with pytest.raises(ValueError, match="no vol available"):
        value_trade(trade, snap(atm_vols={}))
    with pytest.raises(ValueError, match="no forward"):
        value_trade(trade, snap(forwards={}))


def test_bachelier_matches_black_price():
    trade = Trade(legs=[opt("put", 75)])
    a = value_trade(trade, snap()).iloc[0]
    b = value_trade(trade, snap(), model="bachelier").iloc[0]
    assert b["price"] == pytest.approx(a["price"], rel=1e-8)
    assert np.isnan(b["vanna"])


def test_call_spread_extremes_exact():
    s = trade_summary(Trade(legs=[opt("call", 80), opt("call", 90, -1)]), snap())
    debit = (premium("call", 80) - premium("call", 90)) * MULT
    assert s["net_premium"] == pytest.approx(debit)
    assert s["max_loss"] == pytest.approx(-debit)
    assert s["max_profit"] == pytest.approx(10 * MULT - debit)
    assert not s["unbounded_upside"] and not s["unbounded_downside"]
    assert s["breakevens"] == pytest.approx([80 + debit / MULT])
    assert 0 < s["probability_of_profit"] < 1
    json.dumps(s, allow_nan=False)


def test_straddle_breakevens():
    s = trade_summary(Trade(legs=[opt("call", 80), opt("put", 80)]), snap())
    paid = premium("call", 80) + premium("put", 80)
    assert s["breakevens"] == pytest.approx([80 - paid, 80 + paid])
    assert s["unbounded_upside"] and not s["unbounded_downside"]
    assert s["max_loss"] == pytest.approx(-paid * MULT)


def test_unbounded_loss_and_far_breakeven():
    s = trade_summary(Trade(legs=[opt("call", 80, -1, entry_price=60.0)]), snap())
    assert s["unbounded_downside"] and not s["unbounded_upside"]
    assert s["pnl_basis"] == "entry"
    assert s["breakevens"] == pytest.approx([140.0])  # beyond the +60% grid
    assert s["max_profit"] == pytest.approx(60 * MULT)


def test_long_put_profit_is_bounded_at_zero_price():
    s = trade_summary(Trade(legs=[opt("put", 80, entry_price=5.0)]), snap())
    assert s["max_profit"] == pytest.approx(75 * MULT)
    assert not s["unbounded_upside"]


def test_futures_only_summary_without_vol():
    s = trade_summary(Trade(legs=[fut()]), snap(atm_vols={}))
    assert s["probability_of_profit"] is None
    assert s["breakevens"] == pytest.approx([F])
    json.dumps(s, allow_nan=False)


def test_scenario_grid_zero_shift_is_zero():
    trade = Trade(legs=[opt("call", 85), opt("put", 70, -2), fut(-1)])
    g = scenario_grid(trade, snap(), spot_shifts=[0.0], vol_shifts=(0, 0.1), days_forward=(0, 30))
    assert list(g.columns) == ["spot_shift", "vol_shift", "days", "pnl"]
    assert len(g) == 4
    assert g.query("vol_shift == 0 and days == 0")["pnl"].iloc[0] == pytest.approx(0, abs=1e-8)
    assert len(scenario_grid(trade, snap())) == 61


def test_days_past_expiry_is_intrinsic():
    trade = Trade(legs=[opt("call", 75)])
    g = scenario_grid(trade, snap(), spot_shifts=[-0.2, 0.0, 0.2], days_forward=(1000,))
    expected = (np.maximum(F * np.array([0.8, 1.0, 1.2]) - 75, 0) - premium("call", 75)) * MULT
    assert g["pnl"].to_numpy() == pytest.approx(expected)


def test_payoff_columns_and_entry_basis():
    trade = Trade(legs=[opt("call", 80)])
    p = payoff_at_expiry(trade, snap(), spot_shifts=[0.25])
    assert p["underlying_price"].iloc[0] == 100
    assert np.isnan(p["pnl_vs_entry"].iloc[0])
    assert p["pnl"].iloc[0] == p["pnl_vs_mark"].iloc[0] == pytest.approx((20 - premium("call", 80)) * MULT)
    entered = Trade(legs=[opt("call", 80, entry_price=4.0), fut(-1, entry_price=82.0)])
    p = payoff_at_expiry(entered, snap(), spot_shifts=[0.25])
    assert p["pnl"].iloc[0] == p["pnl_vs_entry"].iloc[0] == pytest.approx((20 - 4 - 18) * MULT)


def test_greek_ladder_matches_value_trade():
    trade = Trade(legs=[opt("call", 85, 3), fut(-1)])
    ladder = greek_ladder(trade, snap(), spot_shifts=[-0.1, 0.0])
    total = value_trade(trade, snap()).iloc[-1]
    row = ladder.iloc[1]
    for key in ("value", "delta_lots", "delta", "gamma", "vega", "theta", "vanna", "volga", "charm"):
        assert row[key] == pytest.approx(total[key])
    assert row["pnl"] == pytest.approx(0, abs=1e-8)


def test_multi_product_notes():
    s = trade_summary(Trade(legs=[fut(1), fut(-1, "NGZ26")]), snap())
    assert any("multi-product" in n for n in s["notes"])


def test_vol_shift_is_absolute_points():
    from energylab.analytics import value_trade

    trade = Trade(legs=[opt("call", 85)])
    vega = value_trade(trade, snap()).set_index("leg").loc["TOTAL", "vega"]  # $ per vol point
    g = scenario_grid(trade, snap(), spot_shifts=[0.0], vol_shifts=(0.01,))
    assert g["pnl"].iloc[0] == pytest.approx(vega, rel=2e-2)
