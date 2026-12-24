import numpy as np
import pytest

from energylab.pricing import (
    bachelier,
    bachelier_greeks,
    black76,
    black76_greeks,
    implied_vol,
    strike_from_delta,
)

F, K, T, S, R = 80.0, 85.0, 0.4, 0.35, 0.04


def test_put_call_parity():
    c = black76(F, K, T, S, R, "call")
    p = black76(F, K, T, S, R, "put")
    assert c - p == pytest.approx(np.exp(-R * T) * (F - K), abs=1e-10)


def test_expired_is_intrinsic():
    assert black76(90, 85, 0.0, 0.3, 0.0, "call") == pytest.approx(5.0)
    assert black76(80, 85, 0.0, 0.3, 0.0, "put") == pytest.approx(5.0)


@pytest.mark.parametrize("kind", ["call", "put"])
def test_greeks_match_finite_differences(kind):
    g = black76_greeks(F, K, T, S, R, kind)
    h = 1e-3
    fd_delta = (black76(F + h, K, T, S, R, kind) - black76(F - h, K, T, S, R, kind)) / (2 * h)
    fd_gamma = (black76(F + h, K, T, S, R, kind) - 2 * black76(F, K, T, S, R, kind)
                + black76(F - h, K, T, S, R, kind)) / h**2
    fd_vega = (black76(F, K, T, S + h, R, kind) - black76(F, K, T, S - h, R, kind)) / (2 * h) / 100
    dt = 1 / 365
    fd_theta = black76(F, K, T - dt, S, R, kind) - black76(F, K, T, S, R, kind)
    d = lambda f, s, t: float(black76_greeks(f, K, t, s, R, kind)["delta"])  # noqa: E731
    fd_vanna = (d(F, S + h, T) - d(F, S - h, T)) / (2 * h) / 100
    fd_charm = d(F, S, T - dt) - d(F, S, T)
    v = lambda s: float(black76_greeks(F, K, T, s, R, kind)["vega"])  # noqa: E731
    fd_volga = (v(S + h) - v(S - h)) / (2 * h) / 100
    assert g["delta"] == pytest.approx(fd_delta, rel=1e-5)
    assert g["gamma"] == pytest.approx(fd_gamma, rel=1e-3)
    assert g["vega"] == pytest.approx(fd_vega, rel=1e-5)
    assert g["theta"] == pytest.approx(fd_theta, rel=1e-2)
    assert g["vanna"] == pytest.approx(fd_vanna, rel=1e-4)
    assert g["volga"] == pytest.approx(fd_volga, rel=1e-3)
    assert g["charm"] == pytest.approx(fd_charm, rel=2e-2)


def test_implied_vol_roundtrip():
    for kind in ("call", "put"):
        p = black76(F, K, T, S, R, kind)
        assert implied_vol(p, F, K, T, R, kind) == pytest.approx(S, abs=1e-8)
    assert np.isnan(implied_vol(0.0, F, K, T, R, "call"))


def test_bachelier_negative_prices_and_iv():
    p = bachelier(-2.0, -1.0, 0.25, 4.0, 0.0, "call")
    assert p > 0
    assert implied_vol(p, -2.0, -1.0, 0.25, 0.0, "call", model="bachelier") == pytest.approx(4.0, rel=1e-7)
    g = bachelier_greeks(0.0, 0.0, 1.0, 1.0)
    assert g["delta"] == pytest.approx(0.5)


def test_strike_from_delta():
    k = strike_from_delta(F, T, S, 0.25, R, "call")
    assert float(black76_greeks(F, k, T, S, R, "call")["delta"]) == pytest.approx(0.25, abs=1e-8)
    kp = strike_from_delta(F, T, S, -0.25, R, "put")
    assert float(black76_greeks(F, kp, T, S, R, "put")["delta"]) == pytest.approx(-0.25, abs=1e-8)
