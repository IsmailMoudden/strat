"""Options-on-futures pricing: Black-76 (lognormal) and Bachelier (normal), greeks and implied vol.

Conventions (all functions are numpy-vectorised):
- F futures price, K strike, T years (ACT/365), sigma decimal vol (Black) or price-unit vol (Bachelier),
  r continuously-compounded discount rate, kind "call"/"put" (or "c"/"p").
- Greeks are per one lot-unit of the quote (multiply by quantity x multiplier for money).
- vega and volga are per 1 vol point (0.01 for Black, 1 price unit for Bachelier: see docstrings),
  theta and charm are per calendar day, rho per 1% rate move.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

_EPS_T = 1e-8
_EPS_SIG = 1e-8


def _is_call(kind) -> np.ndarray:
    k = np.asarray(kind)
    if k.dtype.kind in "US":
        return np.char.lower(k.astype(str)).astype("U1") == "c"
    return k.astype(bool)


def black76(F, K, T, sigma, r=0.0, kind="call"):
    """Black-76 price of a European option on a futures contract."""
    F, K, T, sigma = (np.asarray(x, dtype=float) for x in (F, K, T, sigma))
    call = _is_call(kind)
    df = np.exp(-r * T)
    intrinsic = np.where(call, np.maximum(F - K, 0.0), np.maximum(K - F, 0.0))
    sT = sigma * np.sqrt(np.maximum(T, 0.0))
    live = (T > _EPS_T) & (sT > _EPS_SIG) & (F > 0) & (K > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = (np.log(F / K) + 0.5 * sT**2) / sT
        d2 = d1 - sT
        c = df * (F * norm.cdf(d1) - K * norm.cdf(d2))
        p = df * (K * norm.cdf(-d2) - F * norm.cdf(-d1))
    price = np.where(call, c, p)
    return np.where(live, price, df * intrinsic)[()]


def black76_greeks(F, K, T, sigma, r=0.0, kind="call") -> dict[str, np.ndarray]:
    """Analytic Black-76 greeks.

    delta dV/dF; gamma d2V/dF2; vega dV/dsigma per 0.01; theta dV/dt per calendar day (negative = decay);
    rho per 0.01 rate; vanna d2V/dF dsigma per 0.01; volga d2V/dsigma2 per (0.01)^2;
    charm d(delta)/dt per calendar day.
    """
    F, K, T, sigma = (np.asarray(x, dtype=float) for x in (F, K, T, sigma))
    call = _is_call(kind)
    Tc = np.maximum(T, _EPS_T)
    sig = np.maximum(sigma, _EPS_SIG)
    df = np.exp(-r * Tc)
    sT = sig * np.sqrt(Tc)
    d1 = (np.log(F / K) + 0.5 * sT**2) / sT
    d2 = d1 - sT
    pdf = norm.pdf(d1)
    price = black76(F, K, T, sigma, r, kind)
    delta = np.where(call, df * norm.cdf(d1), -df * norm.cdf(-d1))
    gamma = df * pdf / (F * sT)
    vega_raw = df * F * pdf * np.sqrt(Tc)
    # dV/dT (time-to-expiry) for Black-76: r*V + df*F*pdf*sig/(2 sqrt T); theta = -dV/dT
    dV_dT = -r * price + df * F * pdf * sig / (2 * np.sqrt(Tc))
    theta = -dV_dT / 365.0
    rho = -Tc * price / 100.0
    vanna_raw = -df * pdf * d2 / sig
    volga_raw = vega_raw * d1 * d2 / sig
    # charm: d(delta)/dt. d(delta)/dT for call = -r*delta + df*pdf * d(d1)/dT
    dd1_dT = -d2 / (2 * Tc)  # since log(F/K) term: d1 = ln(F/K)/(s sqrtT) + s sqrtT/2
    ddelta_dT = np.where(call, -r * delta + df * pdf * dd1_dT, -r * delta + df * pdf * dd1_dT)
    charm = -ddelta_dT / 365.0
    expired = T <= _EPS_T
    itm = np.where(call, F > K, F < K)
    out = {
        "price": np.asarray(price, dtype=float),
        "delta": np.where(expired, np.where(itm, np.where(call, 1.0, -1.0), 0.0), delta),
        "gamma": np.where(expired, 0.0, gamma),
        "vega": np.where(expired, 0.0, vega_raw / 100.0),
        "theta": np.where(expired, 0.0, theta),
        "rho": np.where(expired, 0.0, rho),
        "vanna": np.where(expired, 0.0, vanna_raw / 100.0),
        "volga": np.where(expired, 0.0, volga_raw / 1e4),
        "charm": np.where(expired, 0.0, charm),
    }
    return {k: v[()] for k, v in out.items()}


def bachelier(F, K, T, sigma_n, r=0.0, kind="call"):
    """Bachelier (normal) price; sigma_n is the absolute price vol per sqrt(year). Handles negative F/K."""
    F, K, T, sigma_n = (np.asarray(x, dtype=float) for x in (F, K, T, sigma_n))
    call = _is_call(kind)
    df = np.exp(-r * T)
    s = sigma_n * np.sqrt(np.maximum(T, 0.0))
    intrinsic = np.where(call, np.maximum(F - K, 0.0), np.maximum(K - F, 0.0))
    live = s > _EPS_SIG
    with np.errstate(divide="ignore", invalid="ignore"):
        d = (F - K) / s
        c = df * ((F - K) * norm.cdf(d) + s * norm.pdf(d))
        p = df * ((K - F) * norm.cdf(-d) + s * norm.pdf(d))
    return np.where(live, np.where(call, c, p), df * intrinsic)[()]


def bachelier_greeks(F, K, T, sigma_n, r=0.0, kind="call") -> dict[str, np.ndarray]:
    """Bachelier greeks. vega per 1 price-unit of normal vol; theta per calendar day."""
    F, K, T, sigma_n = (np.asarray(x, dtype=float) for x in (F, K, T, sigma_n))
    call = _is_call(kind)
    Tc = np.maximum(T, _EPS_T)
    df = np.exp(-r * Tc)
    s = np.maximum(sigma_n * np.sqrt(Tc), _EPS_SIG)
    d = (F - K) / s
    price = bachelier(F, K, T, sigma_n, r, kind)
    delta = np.where(call, df * norm.cdf(d), -df * norm.cdf(-d))
    gamma = df * norm.pdf(d) / s
    vega = df * np.sqrt(Tc) * norm.pdf(d)
    theta = -(-r * price + df * sigma_n * norm.pdf(d) / (2 * np.sqrt(Tc))) / 365.0
    return {k: np.asarray(v, dtype=float)[()] for k, v in
            {"price": price, "delta": delta, "gamma": gamma, "vega": vega, "theta": theta}.items()}


def implied_vol(price, F, K, T, r=0.0, kind="call", model: str = "black76",
                lo: float | None = None, hi: float | None = None) -> float:
    """Invert one option price to vol. Returns nan if price is outside no-arbitrage bounds."""
    price, F, K, T = float(price), float(F), float(K), float(T)
    if T <= 0 or price <= 0:
        return float("nan")
    df = np.exp(-r * T)
    call = bool(_is_call(kind))
    intrinsic = df * max(F - K, 0.0) if call else df * max(K - F, 0.0)
    upper = df * F if call else df * K
    if model == "black76":
        if not (intrinsic - 1e-12 <= price < upper) or F <= 0 or K <= 0:
            return float("nan")
        f = lambda s: float(black76(F, K, T, s, r, kind)) - price  # noqa: E731
        lo, hi = lo or 1e-4, hi or 10.0
    elif model == "bachelier":
        if price < intrinsic - 1e-12:
            return float("nan")
        f = lambda s: float(bachelier(F, K, T, s, r, kind)) - price  # noqa: E731
        lo, hi = lo or 1e-6, hi or max(abs(F), abs(K), 1.0) * 10
    else:
        raise ValueError(model)
    try:
        if f(lo) > 0:
            return float("nan")
        return float(brentq(f, lo, hi, xtol=1e-10, maxiter=200))
    except ValueError:
        return float("nan")


def black_to_normal_vol(F, K, T, sigma) -> float:
    """Convert a Black vol to the Bachelier vol giving the same price (useful for spreads near zero)."""
    p = float(black76(F, K, T, sigma, 0.0, "call"))
    return implied_vol(p, F, K, T, 0.0, "call", model="bachelier")


def strike_from_delta(F, T, sigma, delta, r=0.0, kind="call") -> float:
    """Strike with the given Black-76 forward delta (delta of a put is negative)."""
    df = np.exp(-r * T)
    sT = sigma * np.sqrt(T)
    if bool(_is_call(kind)):
        d1 = norm.ppf(delta / df)
    else:
        d1 = -norm.ppf(-delta / df)
    return float(F * np.exp(-d1 * sT + 0.5 * sT**2))
