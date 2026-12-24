"""Implied-volatility surfaces for options on futures: flat, parametric and raw SVI.

All surfaces answer ``vol(F, K, T)`` with a Black (lognormal) decimal vol and follow sticky-moneyness
in the forward they are given. SVI is parametrised in total variance ``w = iv**2 * T`` against log
moneyness ``k = ln(K/F)``. These are research fits on free data: calendar arbitrage is not enforced.
"""
from __future__ import annotations

import datetime as dt
import logging
from typing import Protocol, runtime_checkable

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from energylab.contracts import year_fraction
from energylab.pricing import black76_greeks, implied_vol, strike_from_delta

log = logging.getLogger(__name__)

_MIN_T = 1.0 / 365.0
_MIN_POINTS = 5
_PROXY_RATE = 0.04


@runtime_checkable
class VolSurface(Protocol):
    """Anything that maps (forward, strike, time to expiry) to a Black implied vol."""

    def vol(self, F: float, K: float | np.ndarray, T: float) -> float | np.ndarray:
        """Black vol (decimal) for strike(s) K on forward F with T years to expiry."""
        ...

    def describe(self) -> dict:
        """Source, parameters and caveats of the surface."""
        ...


class FlatSurface:
    """A single vol for every strike and expiry."""

    def __init__(self, atm: float) -> None:
        """Build a flat surface from one decimal vol, which must be positive and finite."""
        if not (np.isfinite(atm) and atm > 0):
            raise ValueError(f"flat vol must be a positive finite number, got {atm!r}")
        self.atm = float(atm)

    def vol(self, F: float, K: float | np.ndarray, T: float) -> float | np.ndarray:
        """Return the flat vol, broadcast to the shape of K."""
        return np.full(np.shape(K), self.atm)[()]

    def describe(self) -> dict:
        """Describe the surface."""
        return {"source": "flat", "params": {"atm": self.atm}, "caveats": ["no smile, no term structure"]}


class ParametricSurface:
    """Quadratic smile ``atm(T) * (1 + skew*k + curvature*k**2)`` with ``k = ln(K/F)/sqrt(T)``.

    ``atm`` is a constant or a ``{T: vol}`` term structure, interpolated linearly in total variance with
    flat vol outside the quoted range. T is floored at one day in the moneyness scaling and the result is
    clipped to ``[floor, cap]`` so that very short expiries cannot produce absurd wing vols.
    """

    def __init__(
        self,
        atm: dict[float, float] | float,
        skew: float = -0.10,
        curvature: float = 0.25,
        floor: float = 0.05,
        cap: float = 5.0,
    ) -> None:
        """Store the ATM term structure and smile coefficients."""
        if isinstance(atm, dict):
            if not atm:
                raise ValueError("atm term structure is empty")
            items = sorted((float(t), float(v)) for t, v in atm.items())
        else:
            items = [(1.0, float(atm))]
        if any(t <= 0 or not (np.isfinite(v) and v > 0) for t, v in items):
            raise ValueError("atm needs positive expiries and positive finite vols")
        self._t = np.array([t for t, _ in items])
        self._v = np.array([v for _, v in items])
        self.skew, self.curvature = float(skew), float(curvature)
        self.floor, self.cap = float(floor), float(cap)

    def atm_vol(self, T: float) -> float:
        """ATM vol at expiry T."""
        if T <= self._t[0]:
            return float(self._v[0])
        if T >= self._t[-1]:
            return float(self._v[-1])
        w = np.interp(T, self._t, self._v**2 * self._t)
        return float(np.sqrt(w / T))

    def vol(self, F: float, K: float | np.ndarray, T: float) -> float | np.ndarray:
        """Smile vol for strike(s) K."""
        k = np.log(np.asarray(K, dtype=float) / F) / np.sqrt(max(T, _MIN_T))
        sigma = self.atm_vol(T) * (1.0 + self.skew * k + self.curvature * k**2)
        return np.clip(sigma, self.floor, self.cap)[()]

    def describe(self) -> dict:
        """Describe the surface."""
        return {
            "source": "parametric",
            "params": {
                "atm": {float(t): float(v) for t, v in zip(self._t, self._v, strict=True)},
                "skew": self.skew,
                "curvature": self.curvature,
                "floor": self.floor,
                "cap": self.cap,
            },
            "caveats": ["assumed smile shape, not calibrated to market quotes"],
        }


def _svi_w(k: np.ndarray, a: float, b: float, rho: float, m: float, sigma: float) -> np.ndarray:
    """Raw SVI total variance."""
    x = k - m
    return a + b * (rho * x + np.sqrt(x**2 + sigma**2))


def _svi_butterfly_g(k: np.ndarray, a: float, b: float, rho: float, m: float, sigma: float) -> np.ndarray:
    """Gatheral's g(k); a negative value means a negative implied density (butterfly arbitrage)."""
    x = k - m
    root = np.sqrt(x**2 + sigma**2)
    w = np.maximum(_svi_w(k, a, b, rho, m, sigma), 1e-10)
    w1 = b * (rho + x / root)
    w2 = b * sigma**2 / root**3
    return (1 - k * w1 / (2 * w)) ** 2 - w1**2 / 4 * (1 / w + 0.25) + w2 / 2


def fit_svi(k: np.ndarray, iv: np.ndarray, T: float) -> dict:
    """Fit raw SVI ``a, b, rho, m, sigma`` to one smile by bounded least squares on implied vols.

    Soft penalties discourage butterfly arbitrage (Gatheral's g >= 0), negative total variance and wing
    slopes above Lee's bound ``b*(1+|rho|) <= 2``. Several starting points are tried and the best is kept.
    Returns the five parameters plus ``T``, ``rmse`` (in vol), ``n``, ``k_min``, ``k_max`` and ``min_g``.
    """
    k = np.asarray(k, dtype=float).ravel()
    iv = np.asarray(iv, dtype=float).ravel()
    if k.shape != iv.shape:
        raise ValueError("k and iv must have the same length")
    ok = np.isfinite(k) & np.isfinite(iv) & (iv > 0)
    k, iv = k[ok], iv[ok]
    if T <= 0 or len(np.unique(k)) < _MIN_POINTS:
        raise ValueError(f"SVI fit needs T > 0 and at least {_MIN_POINTS} distinct strikes")
    w = iv**2 * T
    w_max, w_min = float(w.max()), float(w.min())
    lower = np.array([-w_max, 0.0, -0.999, k.min() - 0.5, 1e-3])
    upper = np.array([2 * w_max, 2.0, 0.999, k.max() + 0.5, 2.0])
    grid = np.linspace(min(k.min(), 0.0) - 0.5, max(k.max(), 0.0) + 0.5, 101)

    def residuals(p: np.ndarray) -> np.ndarray:
        a, b, rho, m, sig = p
        model = np.sqrt(np.maximum(_svi_w(k, *p), 1e-12) / T)
        butterfly = np.maximum(-_svi_butterfly_g(grid, *p), 0.0)
        negative = max(-(a + b * sig * np.sqrt(1 - rho**2)), 0.0) / T
        lee = max(b * (1 + abs(rho)) - 2.0, 0.0)
        return np.concatenate([model - iv, 0.1 * butterfly, [10 * negative, lee]])

    b0 = max((w_max - w_min) / max(float(np.ptp(k)), 0.1), 0.01)
    m0 = float(k[np.argmin(w)])
    best = None
    for rho0, sig0, m_start in ((-0.3, 0.1, m0), (0.0, 0.2, 0.0), (0.3, 0.1, m0), (-0.7, 0.3, 0.0)):
        x0 = np.clip([w_min - b0 * sig0, b0, rho0, m_start, sig0], lower, upper)
        sol = least_squares(residuals, x0, bounds=(lower, upper), x_scale="jac",
                            ftol=1e-12, xtol=1e-12, gtol=1e-12, max_nfev=600)
        if best is None or sol.cost < best.cost:
            best = sol
    a, b, rho, m, sigma = (float(v) for v in best.x)
    min_g = float(_svi_butterfly_g(grid, a, b, rho, m, sigma).min())
    if min_g < -1e-4:
        log.warning("SVI fit at T=%.3f keeps some butterfly arbitrage (min g = %.4f)", T, min_g)
    rmse = float(np.sqrt(np.mean((np.sqrt(np.maximum(_svi_w(k, *best.x), 1e-12) / T) - iv) ** 2)))
    return {"a": a, "b": b, "rho": rho, "m": m, "sigma": sigma, "T": float(T), "rmse": rmse,
            "n": int(len(k)), "k_min": float(k.min()), "k_max": float(k.max()), "min_g": min_g}


class SVISurface:
    """Raw SVI slices per expiry, linear in total variance across T, flat vol outside the fitted range."""

    def __init__(self, slices: list[dict], source: str = "svi", caveats: list[str] | None = None) -> None:
        """Build from a list of :func:`fit_svi` results (each needs a, b, rho, m, sigma and T)."""
        if not slices:
            raise ValueError("SVISurface needs at least one fitted expiry")
        self.slices = sorted(slices, key=lambda s: s["T"])
        self.source = source
        self.caveats = ["calendar arbitrage not enforced", "wings beyond quoted strikes are extrapolated"]
        self.caveats += caveats or []

    @classmethod
    def fit(cls, quotes: pd.DataFrame, source: str = "svi", caveats: list[str] | None = None) -> SVISurface:
        """Fit one SVI slice per distinct T from columns ``T, k, iv``; thin expiries are skipped."""
        missing = {"T", "k", "iv"} - set(quotes.columns)
        if missing:
            raise ValueError(f"quotes are missing columns {sorted(missing)}")
        slices = []
        for T, grp in quotes.groupby("T", sort=True):
            try:
                slices.append(fit_svi(grp["k"].to_numpy(), grp["iv"].to_numpy(), float(T)))
            except ValueError as e:
                log.warning("skipping expiry T=%.3f: %s", T, e)
        if not slices:
            raise ValueError("no expiry has enough quotes to fit SVI")
        return cls(slices, source=source, caveats=caveats)

    def vol(self, F: float, K: float | np.ndarray, T: float) -> float | np.ndarray:
        """Vol for strike(s) K, interpolated linearly in total variance at fixed log moneyness."""
        k = np.log(np.asarray(K, dtype=float) / F)

        def total_var(s: dict) -> np.ndarray:
            return np.maximum(_svi_w(k, s["a"], s["b"], s["rho"], s["m"], s["sigma"]), 1e-12)

        ts = [s["T"] for s in self.slices]
        if T <= ts[0]:
            return np.sqrt(total_var(self.slices[0]) / ts[0])[()]
        if T >= ts[-1]:
            return np.sqrt(total_var(self.slices[-1]) / ts[-1])[()]
        i = int(np.searchsorted(ts, T, side="right"))
        lam = (T - ts[i - 1]) / (ts[i] - ts[i - 1])
        w = (1 - lam) * total_var(self.slices[i - 1]) + lam * total_var(self.slices[i])
        return np.sqrt(w / T)[()]

    def describe(self) -> dict:
        """Describe the surface."""
        return {"source": self.source, "params": [dict(s) for s in self.slices], "caveats": list(self.caveats)}


def smile_table(surface: VolSurface, F: float, T: float, n: int = 41, width: float = 0.4) -> pd.DataFrame:
    """Tabulate the smile at expiry T on strikes spanning ``+/- width`` in log moneyness.

    Columns are ``strike, k = ln(K/F), vol, delta`` where delta is the undiscounted call delta.
    """
    k = np.linspace(-width, width, n)
    strikes = F * np.exp(k)
    vols = np.broadcast_to(surface.vol(F, strikes, T), strikes.shape).astype(float)
    delta = black76_greeks(F, strikes, T, vols, 0.0, "call")["delta"]
    return pd.DataFrame({"strike": strikes, "k": k, "vol": vols, "delta": delta})


def _vol_at_delta(surface: VolSurface, F: float, T: float, delta: float, kind: str) -> float:
    """Solve the fixed point between the delta-implied strike and the smile vol at that strike."""
    sigma = float(surface.vol(F, F, T))
    for _ in range(200):
        strike = strike_from_delta(F, T, sigma, delta, 0.0, kind)
        new = float(surface.vol(F, strike, T))
        if abs(new - sigma) < 1e-10:
            return new
        sigma = 0.5 * (sigma + new)
    log.warning("delta strike iteration did not converge (delta=%s, T=%.3f)", delta, T)
    return sigma


def skew_metrics(surface: VolSurface, F: float, T: float) -> dict:
    """ATM vol, 25/10-delta risk reversals and butterflies, and the ATM slope dvol/dln(K/F).

    Deltas are undiscounted forward deltas. Risk reversal is call vol minus put vol; butterfly is the
    average wing vol minus ATM.
    """
    if T <= 0:
        raise ValueError("skew metrics need T > 0")
    atm = float(surface.vol(F, F, T))
    out = {"atm": atm}
    for d in (25, 10):
        call = _vol_at_delta(surface, F, T, d / 100, "call")
        put = _vol_at_delta(surface, F, T, -d / 100, "put")
        out[f"rr{d}"] = call - put
        out[f"bf{d}"] = 0.5 * (call + put) - atm
    h = 1e-4
    up, down = surface.vol(F, F * np.exp(h), T), surface.vol(F, F * np.exp(-h), T)
    out["skew_slope"] = float((up - down) / (2 * h))
    return out


def proxy_surface_from_chain(chain: pd.DataFrame, spot: float, asof: dt.date) -> SVISurface:
    """Fit an SVI surface to a US ETF option chain (USO, UNG) as a proxy for futures-option smiles.

    Uses out-of-the-money options only, at the mid where the bid is positive, and recomputes implied
    vols with Black-76 treating spot as the forward (r = 4%). Vols outside 2%-300% are dropped, as are
    expiries with fewer than 5 usable strikes. Apply the result by moneyness, not by ETF strike level.
    """
    if not spot > 0:
        raise ValueError("spot must be positive")
    df = chain.copy()
    if "T" not in df.columns:
        df["T"] = [year_fraction(asof, pd.Timestamp(e).date()) for e in df["expiry"]]
    is_call = df["kind"].astype(str).str.lower().str.startswith("c")
    otm = np.where(is_call, df["strike"] >= spot, df["strike"] < spot)
    df = df[otm & (df["bid"] > 0) & (df["mid"] > 0) & (df["T"] > 0)]
    rows = []
    for r in df.itertuples(index=False):
        iv = implied_vol(r.mid, spot, r.strike, r.T, _PROXY_RATE, str(r.kind))
        if 0.02 <= iv <= 3.0:
            rows.append((float(r.T), float(np.log(r.strike / spot)), iv))
    quotes = pd.DataFrame(rows, columns=["T", "k", "iv"])
    caveats = [
        "ETF option proxy (e.g. USO/UNG), not a futures-options surface",
        "ETF spot used as forward with r=4%; American exercise, roll yield and fees ignored",
        f"delayed quotes as of {asof.isoformat()}",
    ]
    return SVISurface.fit(quotes, source="ETF option proxy (not a futures-options surface)", caveats=caveats)
