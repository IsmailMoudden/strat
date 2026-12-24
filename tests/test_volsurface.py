import datetime as dt

import numpy as np
import pandas as pd
import pytest

from energylab.pricing import black76, black76_greeks
from energylab.volsurface import (
    FlatSurface,
    ParametricSurface,
    SVISurface,
    VolSurface,
    fit_svi,
    proxy_surface_from_chain,
    skew_metrics,
    smile_table,
)

TRUE = {"a": 0.02, "b": 0.10, "rho": -0.35, "m": 0.03, "sigma": 0.15}
T = 0.5


def svi_iv(k, t=T, **p):
    p = p or TRUE
    w = p["a"] + p["b"] * (p["rho"] * (k - p["m"]) + np.sqrt((k - p["m"]) ** 2 + p["sigma"] ** 2))
    return np.sqrt(w / t)


def test_svi_fit_recovers_parameters():
    k = np.linspace(-0.5, 0.5, 25)
    fit = fit_svi(k, svi_iv(k), T)
    for name, value in TRUE.items():
        assert fit[name] == pytest.approx(value, abs=1e-3)
    assert fit["rmse"] < 1e-5
    assert fit["min_g"] > 0


def test_svi_fit_needs_five_points():
    with pytest.raises(ValueError):
        fit_svi(np.array([0.0, 0.1, 0.2, 0.3]), np.full(4, 0.3), T)


def test_svi_surface_interpolates_total_variance_and_extrapolates_flat():
    k = np.linspace(-0.4, 0.4, 15)
    quotes = pd.concat([
        pd.DataFrame({"T": 0.25, "k": k, "iv": 0.40}),
        pd.DataFrame({"T": 1.0, "k": k, "iv": 0.30}),
    ])
    s = SVISurface.fit(quotes)
    assert isinstance(s, VolSurface)
    w_mid = 0.5 * (0.4**2 * 0.25 + 0.3**2 * 1.0)
    assert s.vol(80, 80, 0.625) == pytest.approx(np.sqrt(w_mid / 0.625), abs=1e-4)
    assert s.vol(80, 80, 0.05) == pytest.approx(0.40, abs=1e-4)
    assert s.vol(80, 80, 3.0) == pytest.approx(0.30, abs=1e-4)
    assert s.vol(80, np.array([70.0, 90.0]), 0.5).shape == (2,)


def test_parametric_atm_equals_input():
    s = ParametricSurface({0.25: 0.40, 1.0: 0.30})
    assert s.vol(80, 80, 0.25) == pytest.approx(0.40)
    assert s.vol(80, 80, 1.0) == pytest.approx(0.30)
    assert s.vol(80, 80, 2.0) == pytest.approx(0.30)
    assert 0.30 < s.vol(80, 80, 0.5) < 0.40
    assert ParametricSurface(0.35).vol(3.0, 3.0, 0.7) == pytest.approx(0.35)
    assert s.vol(80, 70, 0.5) > s.vol(80, 90, 0.5)  # negative skew


def test_smile_table_and_skew_metrics():
    t = smile_table(FlatSurface(0.3), 80, 0.5, n=11)
    assert list(t.columns) == ["strike", "k", "vol", "delta"]
    assert len(t) == 11 and t["delta"].is_monotonic_decreasing
    flat = skew_metrics(FlatSurface(0.3), 80, 0.5)
    assert flat["atm"] == pytest.approx(0.3)
    for key in ("rr25", "bf25", "rr10", "bf10", "skew_slope"):
        assert flat[key] == pytest.approx(0.0, abs=1e-9)
    smile = skew_metrics(ParametricSurface(0.35), 80, 0.5)
    assert smile["rr25"] < 0 < smile["bf25"]
    assert smile["bf10"] > smile["bf25"]
    assert smile["skew_slope"] == pytest.approx(0.35 * -0.10 / np.sqrt(0.5), rel=1e-4)


def test_skew_metrics_strikes_are_self_consistent():
    surface = ParametricSurface(0.35)
    m = skew_metrics(surface, 80, 0.5)
    call_vol = m["atm"] + m["bf25"] + m["rr25"] / 2
    t = smile_table(surface, 80, 0.5, n=4001)
    strike = np.interp(0.25, t["delta"][::-1], t["strike"][::-1])
    assert surface.vol(80, strike, 0.5) == pytest.approx(call_vol, abs=1e-4)
    assert float(black76_greeks(80, strike, 0.5, call_vol, 0.0, "call")["delta"]) == pytest.approx(0.25, abs=1e-3)


def test_proxy_surface_from_chain():
    asof, spot, rows = dt.date(2026, 1, 2), 75.0, []
    for days in (30, 180):
        t = days / 365
        for strike in np.arange(60.0, 91.0, 2.5):
            for kind in ("call", "put"):
                mid = float(black76(spot, strike, t, 0.35, 0.04, kind))
                rows.append((asof + dt.timedelta(days), t, strike, kind, mid * 0.99, mid * 1.01, mid, mid, 9.9, 1))
    # zero-bid junk and an expiry that is too thin are ignored
    rows.append((asof + dt.timedelta(30), 30 / 365, 120.0, "call", 0.0, 9.0, 4.5, 0.0, 9.9, 0))
    rows.append((asof + dt.timedelta(365), 1.0, 80.0, "call", 8.0, 8.2, 8.1, 8.1, 9.9, 1))
    chain = pd.DataFrame(rows, columns=["expiry", "T", "strike", "kind", "bid", "ask", "mid", "last", "iv",
                                        "open_interest"])
    s = proxy_surface_from_chain(chain, spot, asof)
    assert len(s.slices) == 2
    assert s.vol(spot, spot, 0.25) == pytest.approx(0.35, abs=1e-3)
    d = s.describe()
    assert "proxy" in d["source"] and "not a futures-options surface" in d["source"]
