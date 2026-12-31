"""Volatility models used to price options in a replay. All are causal: vol(date, ...) uses data <= date."""
from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence
from typing import Protocol, runtime_checkable

import numpy as np
import pandas as pd

from energylab.backtest._series import clean_prices, to_day


@runtime_checkable
class VolModel(Protocol):
    def vol(self, date: dt.date, F: float, K: float, T: float) -> float:
        """Black-76 vol (decimal) for strike K, forward F, T years, using only information up to `date`."""
        ...


class ConstantVolModel:
    """One flat vol for every date, strike and tenor."""

    def __init__(self, vol: float):
        if not vol >= 0:
            raise ValueError("vol must be >= 0")
        self.sigma = float(vol)

    def vol(self, date: dt.date, F: float, K: float, T: float) -> float:
        return self.sigma

    def describe(self) -> str:
        return f"Constant flat vol of {self.sigma:.1%} for every date, strike and tenor (no smile, no term structure)."


class ImpliedIndexVolModel:
    """ATM = a published implied-vol index (e.g. OVX for WTI) known at the close of each date, minus
    ``atm_adjust``; same quadratic smile as RealizedVolModel. OVX follows the VIX method (a variance-swap-like
    level that includes the skew), so it sits above at-the-money vol; ``atm_adjust`` (decimal) lowers it.
    Returns nan before the index starts or when its last print is more than ``max_stale_days`` old."""

    def __init__(
        self,
        index: pd.Series,
        name: str = "OVX",
        atm_adjust: float = 0.0,
        skew: float = -0.10,
        curvature: float = 0.25,
        floor: float = 0.05,
        k_clip: float = 2.0,
        max_stale_days: int = 7,
    ):
        s = pd.Series(index, dtype=float).dropna().sort_index()
        s.index = pd.DatetimeIndex(s.index).normalize()
        self._s = s / 100.0 if s.median() > 3 else s  # accept points (35.2) or decimals (0.352)
        self.name = name
        self.atm_adjust = float(atm_adjust)
        self.skew, self.curvature, self.floor, self.k_clip = float(skew), float(curvature), float(floor), float(k_clip)
        self.max_stale = pd.Timedelta(days=max_stale_days)

    def atm(self, date: dt.date) -> float:
        d = to_day(date)
        i = self._s.index.searchsorted(d, side="right") - 1
        if i < 0 or d - self._s.index[i] > self.max_stale:
            return float("nan")
        return max(float(self._s.iloc[i]) - self.atm_adjust, self.floor)

    def vol(self, date: dt.date, F: float, K: float, T: float) -> float:
        atm = self.atm(date)
        if math.isnan(atm):
            return atm
        k = 0.0
        if F > 0 and K > 0:
            k = math.log(K / F) / math.sqrt(max(T, 1.0 / 365.0))
            k = min(max(k, -self.k_clip), self.k_clip)
        return max(atm * (1.0 + self.skew * k + self.curvature * k * k), self.floor)

    def describe(self) -> str:
        adj = f" minus {self.atm_adjust:.1%}" if self.atm_adjust else ""
        return (
            f"ATM vol = {self.name} at each entry date{adj} (a market implied vol index, 30-day, for USO options: "
            f"a proxy for CL options, above ATM by construction); smile atm*(1{self.skew:+g}k{self.curvature:+g}k^2) "
            f"with k=ln(K/F)/sqrt(T) clipped to +/-{self.k_clip:g}, floored at {self.floor:.0%}; no term structure."
        )


class RealizedVolModel:
    """ATM = blended trailing realized vol x IV/RV ratio; quadratic smile in k = ln(K/F)/sqrt(T).

    sigma(k) = atm * (1 + skew*k + curvature*k^2), floored at `floor`. k is clipped to +/- `k_clip`
    so that the parabola does not explode for far strikes close to expiry.
    Log returns touching a non-positive price (e.g. WTI in April 2020) are ignored.
    Returns nan while fewer than `min_obs` returns are available. There is no term structure.
    """

    def __init__(
        self,
        prices: pd.Series,
        window_blend: Sequence[int] = (22, 66, 252),
        weights: Sequence[float] = (0.5, 0.3, 0.2),
        iv_rv_ratio: float = 1.10,
        skew: float = -0.10,
        curvature: float = 0.25,
        floor: float = 0.05,
        k_clip: float = 2.0,
        min_obs: int = 20,
        periods_per_year: int = 252,
    ):
        if len(window_blend) != len(weights) or not window_blend:
            raise ValueError("window_blend and weights must have the same non-zero length")
        if min(window_blend) < 2 or min(weights) < 0 or sum(weights) <= 0:
            raise ValueError("windows must be >= 2 and weights non-negative with a positive sum")
        self.window_blend = tuple(int(w) for w in window_blend)
        self.weights = tuple(float(w) / sum(weights) for w in weights)
        self.iv_rv_ratio = float(iv_rv_ratio)
        self.skew = float(skew)
        self.curvature = float(curvature)
        self.floor = float(floor)
        self.k_clip = float(k_clip)

        p = clean_prices(prices)
        ret = np.log(p.where(p > 0)).diff()
        # A window longer than the history so far uses what is available (at least min_obs returns).
        blend = sum(
            w * ret.rolling(n, min_periods=min(n, max(min_obs, 2))).std()
            for n, w in zip(self.window_blend, self.weights, strict=True)
        )
        self._atm = (blend * math.sqrt(periods_per_year) * self.iv_rv_ratio).to_numpy()
        self._dates = p.index

    def atm(self, date: dt.date) -> float:
        i = self._dates.searchsorted(to_day(date), side="right") - 1
        return float(self._atm[i]) if i >= 0 else float("nan")

    def vol(self, date: dt.date, F: float, K: float, T: float) -> float:
        atm = self.atm(date)
        if math.isnan(atm):
            return atm
        k = 0.0
        if F > 0 and K > 0:
            k = math.log(K / F) / math.sqrt(max(T, 1.0 / 365.0))
            k = min(max(k, -self.k_clip), self.k_clip)
        return max(atm * (1.0 + self.skew * k + self.curvature * k * k), self.floor)

    def describe(self) -> str:
        blend = ", ".join(f"{w:.0%} x {n}d" for n, w in zip(self.window_blend, self.weights, strict=True))
        return (
            f"Implied vol is a proxy, not market data: ATM = ({blend} trailing realized vol) x {self.iv_rv_ratio:g}; "
            f"smile atm*(1{self.skew:+g}k{self.curvature:+g}k^2) with k=ln(K/F)/sqrt(T) clipped to "
            f"+/-{self.k_clip:g}, floored at {self.floor:.0%}; same smile for all dates, no term structure."
        )
