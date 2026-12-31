"""Trade analytics: valuation, greek aggregation, scenario and payoff grids, trade summary.

Money figures are price x quantity (signed lots) x multiplier, in the product currency (no FX
conversion). Option premiums carry value; futures are margined and have zero mark value. Across
different products, greeks are summed as money per one quote unit of each underlying, so read them
leg by leg for cross-product trades.

Scenario conventions: spot and vol shifts are relative (``F*(1+s)``, ``vol*(1+v)``), the same spot
shift applies to every forward, and vols are sticky-strike (each leg keeps today's vol).
"""
from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd
from scipy.stats import norm

from energylab.contracts import year_fraction
from energylab.instruments import Leg, MarketSnapshot, Trade
from energylab.pricing import bachelier, bachelier_greeks, black76, black76_greeks, black_to_normal_vol
from energylab.volsurface import FlatSurface, VolSurface

log = logging.getLogger(__name__)

SurfaceArg = VolSurface | dict[str, VolSurface] | None
Model = Literal["black76", "bachelier"]

GREEKS = ("delta", "gamma", "vega", "theta", "vanna", "volga", "charm")
_DEFAULT_SHIFTS = tuple(np.round(np.linspace(-0.3, 0.3, 61), 10))


@dataclass(frozen=True)
class _Priced:
    """One leg resolved against the snapshot."""

    leg: Leg
    forward: float
    T: float
    vol: float  # vol fed to the pricing model (normal vol under Bachelier); NaN if not needed
    price: float

    @property
    def size(self) -> float:
        return self.leg.quantity * self.leg.multiplier


def _forward(snap: MarketSnapshot, leg: Leg) -> float:
    try:
        return float(snap.forwards[leg.contract])
    except KeyError as e:
        raise ValueError(f"no forward price for {leg.contract} in the market snapshot") from e


def _surface_for(leg: Leg, surface: SurfaceArg) -> VolSurface | None:
    if isinstance(surface, dict):
        return surface.get(leg.contract, surface.get(leg.symbol))
    return surface


def _black_vol(leg: Leg, snap: MarketSnapshot, surface: SurfaceArg, F: float, T: float) -> float:
    """Leg vol, else the supplied surface, else a flat surface on the snapshot ATM vol."""
    if leg.vol is not None:
        return float(leg.vol)
    surf = _surface_for(leg, surface)
    if surf is None:
        if leg.contract not in snap.atm_vols:
            raise ValueError(
                f"no vol available for option leg {leg.label()}: set leg.vol, pass a surface, "
                f"or add atm_vols[{leg.contract!r}] to the snapshot"
            )
        surf = FlatSurface(snap.atm_vols[leg.contract])
    vol = float(surf.vol(F, leg.strike, T))
    if not np.isfinite(vol):
        raise ValueError(f"surface returned a non-finite vol for {leg.label()}")
    return vol


def _price(leg: Leg, F, T: float, vol: float, rate: float, model: Model) -> np.ndarray:
    """Model price per quote unit; F may be an array."""
    if leg.kind == "future":
        return np.asarray(F, dtype=float)
    fn = black76 if model == "black76" else bachelier
    return np.asarray(fn(F, leg.strike, T, 0.0 if T <= 0 else vol, rate, leg.kind), dtype=float)


def _greeks(leg: Leg, F, T: float, vol: float, rate: float, model: Model) -> dict[str, np.ndarray]:
    """Per-unit greeks; F may be an array. Greeks a model does not provide are NaN."""
    shape = np.shape(F)
    if leg.kind == "future":
        return {g: np.full(shape, 1.0 if g == "delta" else 0.0) for g in GREEKS}
    fn = black76_greeks if model == "black76" else bachelier_greeks
    raw = fn(F, leg.strike, T, vol if np.isfinite(vol) else 0.0, rate, leg.kind)
    return {g: np.broadcast_to(raw.get(g, np.nan), shape).astype(float) for g in GREEKS}


def _resolve(trade: Trade, snap: MarketSnapshot, surface: SurfaceArg, model: Model = "black76") -> list[_Priced]:
    if model not in ("black76", "bachelier"):
        raise ValueError(f"unknown model {model!r}")
    out = []
    for leg in trade.legs:
        F = _forward(snap, leg)
        T = year_fraction(snap.asof, leg.expiry)
        vol = float("nan")
        if leg.kind != "future" and T > 0:
            vol = _black_vol(leg, snap, surface, F, T)
            if model == "bachelier":
                vol = _to_normal(F, float(leg.strike), T, vol)
        price = float(_price(leg, F, T, vol, snap.rate, model))
        out.append(_Priced(leg, F, T, vol, price))
    return out


def _to_normal(F: float, K: float, T: float, vol: float) -> float:
    """Equivalent normal vol of a Black vol; for non-positive F or K the input is already a normal vol."""
    if F <= 0 or K <= 0:
        log.warning("non-positive forward/strike: treating vol %.4f as a normal (price-unit) vol", vol)
        return vol
    normal = black_to_normal_vol(F, K, T, vol)
    return normal if np.isfinite(normal) else vol * float(np.sqrt(F * K))


def _value(p: _Priced, price) -> np.ndarray:
    """Money mark value of a leg at the given price(s); futures carry none."""
    return np.zeros(np.shape(price)) if p.leg.kind == "future" else np.asarray(price) * p.size


def value_trade(
    trade: Trade, snap: MarketSnapshot, surface: SurfaceArg = None, model: Model = "black76"
) -> pd.DataFrame:
    """Value every leg and total the trade.

    One row per leg plus ``TOTAL``. ``price`` is per quote unit, ``value`` is money (zero for futures),
    greek columns are money (greek x lots x multiplier) and ``delta_lots`` is delta x lots. All vol
    inputs are Black vols; with ``model="bachelier"`` they are converted to the price-equivalent normal
    vol, vega is per one price unit of normal vol and vanna/volga/charm are NaN.
    """
    rows = []
    for p in _resolve(trade, snap, surface, model):
        g = _greeks(p.leg, p.forward, p.T, p.vol, snap.rate, model)
        row = {
            "leg": p.leg.label(), "contract": p.leg.contract, "kind": p.leg.kind, "quantity": p.leg.quantity,
            "forward": p.forward, "strike": np.nan if p.leg.strike is None else p.leg.strike,
            "T": p.T, "vol": p.vol, "price": p.price, "value": float(_value(p, p.price)),
            "delta_lots": float(g["delta"]) * p.leg.quantity,
        }
        row.update({name: float(g[name]) * p.size for name in GREEKS})
        rows.append(row)
    df = pd.DataFrame(rows)
    total = {"leg": "TOTAL", "contract": "", "kind": ""}
    total.update({c: df[c].sum(skipna=False) for c in ("value", "delta_lots", *GREEKS)})
    return pd.concat([df, pd.DataFrame([total])], ignore_index=True)


def scenario_grid(
    trade: Trade,
    snap: MarketSnapshot,
    surface: SurfaceArg = None,
    spot_shifts: Sequence[float] | np.ndarray = _DEFAULT_SHIFTS,
    vol_shifts: Sequence[float] = (0,),
    days_forward: Sequence[int] = (0,),
) -> pd.DataFrame:
    """P&L against today's value over spot, vol and time scenarios, in long format.

    Columns are ``spot_shift, vol_shift, days, pnl``. Spot shifts are relative (0.1 = +10%); vol shifts are
    absolute vol points in decimals (0.05 = +5 vol points, floored at 1% vol). The same spot shift is
    applied to every forward (perfectly correlated move), also for multi-product trades. Rolling
    ``days`` forward shrinks T; an option at or past expiry is worth its intrinsic at the shifted forward.
    """
    legs = _resolve(trade, snap, surface)
    spots = np.atleast_1d(np.asarray(spot_shifts, dtype=float))
    frames = []
    for days in days_forward:
        asof = snap.asof + dt.timedelta(days=int(days))
        for vs in vol_shifts:
            pnl = np.zeros_like(spots)
            for p in legs:
                F = p.forward * (1 + spots)
                if p.leg.kind == "future":
                    pnl += (F - p.forward) * p.size
                    continue
                T = year_fraction(asof, p.leg.expiry)
                vol = max(p.vol + vs, 0.01) if np.isfinite(p.vol) else 0.0
                pnl += (_price(p.leg, F, T, vol, snap.rate, "black76") - p.price) * p.size
            frames.append(pd.DataFrame({"spot_shift": spots, "vol_shift": vs, "days": days, "pnl": pnl}))
    return pd.concat(frames, ignore_index=True)


def _has_all_entries(trade: Trade) -> bool:
    return all(leg.entry_price is not None for leg in trade.legs)


def _expiry_pnl(legs: list[_Priced], shifts: np.ndarray, vs_entry: bool) -> np.ndarray:
    """P&L with options at intrinsic and futures at the shifted forward."""
    pnl = np.zeros_like(shifts)
    for p in legs:
        F = p.forward * (1 + shifts)
        payoff = _price(p.leg, F, 0.0, 0.0, 0.0, "black76")
        if vs_entry:
            ref = p.leg.entry_price
        else:
            ref = p.forward if p.leg.kind == "future" else p.price
        pnl += (payoff - ref) * p.size
    return pnl


def payoff_at_expiry(
    trade: Trade,
    snap: MarketSnapshot,
    spot_shifts: Sequence[float] | np.ndarray = _DEFAULT_SHIFTS,
    surface: SurfaceArg = None,
) -> pd.DataFrame:
    """Terminal payoff P&L with every option at intrinsic, ignoring any time value left in later legs.

    Columns: ``spot_shift``, ``underlying_price`` (first leg's contract), ``pnl_vs_mark`` (against
    today's model value), ``pnl_vs_entry`` (NaN unless every leg has an entry price) and ``pnl``, which is
    ``pnl_vs_entry`` when available and ``pnl_vs_mark`` otherwise.
    """
    legs = _resolve(trade, snap, surface)
    shifts = np.atleast_1d(np.asarray(spot_shifts, dtype=float))
    vs_mark = _expiry_pnl(legs, shifts, vs_entry=False)
    entered = _has_all_entries(trade)
    vs_entry = _expiry_pnl(legs, shifts, vs_entry=True) if entered else np.full_like(shifts, np.nan)
    return pd.DataFrame({
        "spot_shift": shifts,
        "underlying_price": legs[0].forward * (1 + shifts),
        "pnl_vs_mark": vs_mark,
        "pnl_vs_entry": vs_entry,
        "pnl": vs_entry if entered else vs_mark,
    })


def greek_ladder(
    trade: Trade,
    snap: MarketSnapshot,
    surface: SurfaceArg = None,
    spot_shifts: Sequence[float] | np.ndarray = _DEFAULT_SHIFTS,
) -> pd.DataFrame:
    """Total value, P&L and money greeks of the trade at shifted forwards, today, sticky-strike.

    Columns: ``spot_shift, underlying_price, value, pnl, delta_lots`` and one per greek.
    """
    legs = _resolve(trade, snap, surface)
    shifts = np.atleast_1d(np.asarray(spot_shifts, dtype=float))
    cols = {c: np.zeros_like(shifts) for c in ("value", "pnl", "delta_lots", *GREEKS)}
    for p in legs:
        F = p.forward * (1 + shifts)
        price = _price(p.leg, F, p.T, p.vol, snap.rate, "black76")
        g = _greeks(p.leg, F, p.T, p.vol, snap.rate, "black76")
        cols["value"] += _value(p, price)
        cols["pnl"] += (price - p.price) * p.size
        cols["delta_lots"] += g["delta"] * p.leg.quantity
        for name in GREEKS:
            cols[name] += g[name] * p.size
    return pd.DataFrame({"spot_shift": shifts, "underlying_price": legs[0].forward * (1 + shifts), **cols})


def _num(x) -> float | None:
    """Plain float for JSON; None when not finite."""
    return None if x is None or not np.isfinite(x) else float(x)


def _roots(shifts: np.ndarray, pnl: np.ndarray, tol: float) -> list[float]:
    """Sign changes of a piecewise-linear P&L, located exactly between or on grid points."""
    idx = np.flatnonzero(np.abs(pnl) > tol)
    roots = []
    for i, j in zip(idx[:-1], idx[1:], strict=True):
        if np.sign(pnl[i]) == np.sign(pnl[j]):
            continue
        if j == i + 1:
            roots.append(float(shifts[i] - pnl[i] * (shifts[j] - shifts[i]) / (pnl[j] - pnl[i])))
        else:
            roots.append(float(shifts[i + 1]))
    return roots


def _prob_profit(
    legs: list[_Priced], roots: list[float], vs_entry: bool, sigma: float, T: float, tol: float
) -> float:
    """Lognormal (driftless forward) probability that the terminal P&L is positive."""
    if T <= 0 or sigma <= 0:
        return float(_expiry_pnl(legs, np.zeros(1), vs_entry)[0] > tol)
    edges = [-1.0, *[r for r in roots if r > -1.0], np.inf]
    sT = sigma * np.sqrt(T)
    prob = 0.0
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        mid = lo + 1.0 if np.isinf(hi) else 0.5 * (lo + hi)
        if _expiry_pnl(legs, np.array([mid]), vs_entry)[0] > tol:
            cdf_lo = 0.0 if lo <= -1.0 else norm.cdf((np.log1p(lo) + 0.5 * sT**2) / sT)
            cdf_hi = 1.0 if np.isinf(hi) else norm.cdf((np.log1p(hi) + 0.5 * sT**2) / sT)
            prob += cdf_hi - cdf_lo
    return float(prob)


def trade_summary(trade: Trade, snap: MarketSnapshot, surface: SurfaceArg = None) -> dict:
    """JSON-serialisable digest of a trade: premium, extremes, breakevens, greeks and probability of profit.

    Extremes and breakevens come from the terminal intrinsic payoff over underlying moves from -100%
    (price zero) to at least +60%, with every strike on the grid so piecewise-linear results are exact.
    ``unbounded_upside`` / ``unbounded_downside`` mean unbounded profit / loss as the price rises; the
    reported max is then only the value at the grid edge. P&L is against entry prices when every leg has
    one, else against today's model value. The probability of profit is risk-neutral-style lognormal
    at the last expiry with the first leg's ATM vol (None if no vol is available).
    """
    table = value_trade(trade, snap, surface)
    total = table.iloc[-1]
    legs = _resolve(trade, snap, surface)
    vs_entry = _has_all_entries(trade)
    options = [p for p in legs if p.leg.kind != "future"]

    kinks = [p.leg.strike / p.forward - 1 for p in options if p.forward > 0]
    top = max([0.6, *[k + 0.1 for k in kinks]])
    shifts = np.unique(np.concatenate([[-1.0, top], np.linspace(-0.6, 0.6, 241), kinks]))
    pnl = _expiry_pnl(legs, shifts, vs_entry)
    scale = sum(abs(p.size * p.forward) for p in legs)
    tol = 1e-11 * max(scale, 1.0)

    slope = float((pnl[-1] - pnl[-2]) / (shifts[-1] - shifts[-2]))
    slope_tol = 1e-8 * max(scale, 1.0)
    root_shifts, root_pnl = shifts, pnl
    if abs(slope) > slope_tol and pnl[-1] * slope < 0:  # a breakeven lies beyond the grid
        far = np.array([top - 2 * pnl[-1] / slope])
        root_shifts = np.append(shifts, far)
        root_pnl = np.append(pnl, _expiry_pnl(legs, far, vs_entry))
    roots = _roots(root_shifts, root_pnl, tol)

    first = legs[0]
    T_last = year_fraction(snap.asof, trade.last_expiry)
    surf = _surface_for(first.leg, surface)
    if surf is not None:
        sigma = float(surf.vol(first.forward, first.forward, max(T_last, 1 / 365)))
    else:
        sigma = snap.atm_vols.get(first.leg.contract)
    prob = None
    if sigma is not None:
        prob = _prob_profit(legs, roots, vs_entry, sigma, T_last, tol)

    notes = ["P&L extremes use terminal intrinsic values; prices are assumed non-negative"]
    if len({p.leg.expiry for p in legs}) > 1:
        notes.append("legs expire on different dates: time value of later legs is ignored")
    if len(trade.symbols) > 1:
        notes.append("multi-product: all forwards move by the same percentage; greeks mix underlying units")

    return {
        "name": trade.name,
        "description": trade.describe(),
        "asof": snap.asof.isoformat(),
        "legs": [
            {
                "leg": p.leg.label(), "contract": p.leg.contract, "kind": p.leg.kind,
                "quantity": float(p.leg.quantity), "strike": _num(p.leg.strike), "forward": p.forward,
                "expiry": p.leg.expiry.isoformat(), "T": p.T, "vol": _num(p.vol), "price": p.price,
                "value": float(_value(p, p.price)), "entry_price": _num(p.leg.entry_price),
            }
            for p in legs
        ],
        "net_premium": float(total["value"]),
        "net_premium_entry": (
            float(sum(p.leg.entry_price * p.size for p in options)) if vs_entry else None
        ),
        "pnl_basis": "entry" if vs_entry else "mark",
        "max_profit": float(pnl.max()),
        "max_loss": float(pnl.min()),
        "unbounded_upside": slope > slope_tol,
        "unbounded_downside": slope < -slope_tol,
        "breakevens": [float(first.forward * (1 + r)) for r in roots],
        "breakeven_contract": first.leg.contract,
        "greeks": {name: _num(total[name]) for name in ("delta_lots", *GREEKS)},
        "probability_of_profit": prob,
        "probability_vol": _num(sigma),
        "notes": notes,
    }


def payoff_profile(trade: Trade, snap: MarketSnapshot, surface: SurfaceArg = None, summary: dict | None = None,
                   n: int = 201) -> tuple[dict, dict]:
    """Payoff curves for charts: P&L at expiry, today (model) and halfway to the first expiry, against the
    first leg's futures price. The spot axis spans about 2.5 standard deviations to the last expiry, plus the
    strikes. Returns ``(payoff, ctx)``; ``ctx`` holds the spot shifts, the ladder and the entry offset for
    callers that build more on the same axis."""
    import math

    summary = summary or trade_summary(trade, snap, surface)
    first = trade.legs[0]
    vol = first.vol or snap.atm_vols.get(first.contract) or 0.35
    T = max(year_fraction(snap.asof, trade.last_expiry), 7 / 365)
    w = float(np.clip(2.5 * vol * math.sqrt(T), 0.06, 0.6))
    F0 = snap.forwards[first.contract]
    strikes = [leg.strike / snap.forwards[leg.contract] - 1 for leg in trade.legs if leg.strike]
    shifts = np.unique(np.round(np.concatenate([np.linspace(-w, w, n), [s for s in strikes if abs(s) <= w]]), 10))
    expiry = payoff_at_expiry(trade, snap, shifts, surface)
    offset = 0.0
    if summary["pnl_basis"] == "entry":
        offset = float((expiry["pnl_vs_entry"] - expiry["pnl_vs_mark"]).iloc[0])
    ladder = greek_ladder(trade, snap, surface, shifts)
    days_to_first = max((trade.first_expiry - snap.asof).days, 0)
    mid_days = days_to_first // 2
    mid = scenario_grid(trade, snap, surface, shifts, (0,), (mid_days,)) if mid_days > 0 else None
    payoff = {
        "underlying": first.contract,
        "forward": F0,
        "x": (F0 * (1 + shifts)).round(6).tolist(),
        "shift": shifts.tolist(),
        "expiry": expiry["pnl"].round(2).tolist(),
        "today": (ladder["pnl"] + offset).round(2).tolist(),
        "mid": None if mid is None else (mid["pnl"] + offset).round(2).tolist(),
        "mid_days": mid_days,
        "basis": summary["pnl_basis"],
        "strikes": sorted({float(leg.strike) for leg in trade.legs if leg.strike and leg.contract == first.contract}),
    }
    return payoff, {"shifts": shifts, "w": w, "offset": offset, "ladder": ladder, "days_to_first": days_to_first}
