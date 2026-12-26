"""Calendar (time) spreads and same-tenor regional spreads built from individual futures contracts.

Continuous front-month series cannot give a clean calendar spread: they jump at every roll and mix two
contracts. Here each spread is a fixed pair (or strip) of named contracts, e.g. NG Mar27 - NG Apr27, priced
from that contract's own daily history. Yahoo serves only live contracts (about two years of history each),
so these series are shorter than the continuous ones and carry no multi-year seasonal history.

The contracts are chosen from the as-of date: the first year in which every leg is still at least
``MIN_DAYS_TO_EXPIRY`` days from its last trading day. Each definition documents the desk convention it
follows. A spread's value drifts as its contracts approach expiry (time spreads converge towards the cost of
carry), so a z-score over its life is a description of where it sits, not a stationary signal.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import pandas as pd

from energylab.contracts import MONTH_CODES, PRODUCTS, future_expiry

MIN_DAYS_TO_EXPIRY = 20
MAX_FILL_DAYS = 3
GAL_PRODUCTS = ("HO", "RB")  # quoted USD/gal; calendar spreads are shown in cents per gallon


@dataclass(frozen=True)
class Leg:
    symbol: str
    month: int | str      # delivery month 1..12, or "M1"/"M2"... for the n-th live contract
    year_offset: int = 0  # years after the anchor year (fixed months only)
    coef: float = 1.0


@dataclass(frozen=True)
class CalendarDef:
    name: str
    label: str            # with {y}/{y1} placeholders replaced by the resolved contract codes in `resolve`
    legs: tuple[Leg, ...]
    unit: str
    description: str
    group: str = "Calendar"


CALENDARS: dict[str, CalendarDef] = {
    d.name: d
    for d in (
        CalendarDef("cl_prompt", "WTI M1-M2", (Leg("CL", "M1"), Leg("CL", "M2", coef=-1)), "USD/bbl",
                    "Prompt WTI time spread: positive is backwardation (tight Cushing stocks), negative is "
                    "contango (storage paying)."),
        CalendarDef("cl_red_dec", "WTI Dec/Dec", (Leg("CL", 12), Leg("CL", 12, 1, -1)), "USD/bbl",
                    "Next December against the following December, the most traded long-dated crude spread: "
                    "the market's view of next year's balance."),
        CalendarDef("bz_prompt", "Brent M1-M2", (Leg("BZ", "M1"), Leg("BZ", "M2", coef=-1)), "USD/bbl",
                    "Prompt Brent time spread, the benchmark read of physical tightness in the Atlantic basin."),
        CalendarDef("bz_wti_tenor", "Brent - WTI same tenor", (Leg("BZ", "M3"), Leg("CL", "M3", coef=-1)),
                    "USD/bbl",
                    "Brent minus WTI for the same delivery month, which removes the roll-date mismatch of the "
                    "continuous series. Brent's third live contract is matched with the WTI contract of the "
                    "same month.", "Regional"),
        CalendarDef("ng_hj", "NG Mar/Apr", (Leg("NG", 3), Leg("NG", 4, coef=-1)), "USD/MMBtu",
                    "The 'widowmaker': last winter withdrawal month against first injection month. Prices the "
                    "risk of storage running short at the end of winter."),
        CalendarDef("ng_vf", "NG Oct/Jan", (Leg("NG", 10), Leg("NG", 1, 1, -1)), "USD/MMBtu",
                    "October against the following January: the winter premium a storage owner captures by "
                    "injecting in autumn and withdrawing in deep winter (negative = winter premium)."),
        CalendarDef("rb_hj", "RBOB Apr/Mar", (Leg("RB", 4), Leg("RB", 3, coef=-1)), "c/gal",
                    "April (summer-grade RVP spec) against March (winter grade): the gasoline grade switch "
                    "premium."),
        CalendarDef("ho_fn", "ULSD Jan/Jul", (Leg("HO", 1), Leg("HO", 7, coef=-1)), "c/gal",
                    "Winter against summer distillate: the heating-season premium."),
        CalendarDef("ttf_gk", "TTF Feb/May", (Leg("TTF", 2), Leg("TTF", 5, coef=-1)), "EUR/MWh",
                    "Late-winter against first injection-season month on the Dutch hub: the market's price for "
                    "end-of-winter storage adequacy in Europe. Yahoo lists only a few TTF contracts, so this "
                    "is the winter-summer pair it can price."),
        CalendarDef("ng_winter_strip", "NG winter - summer strip",
                    tuple([Leg("NG", m, 0, 1 / 3) for m in (11, 12)] + [Leg("NG", 1, 1, 1 / 3)]
                          + [Leg("NG", m, 0, -1 / 3) for m in (6, 7, 8)]),
                    "USD/MMBtu",
                    "Nov-Jan strip minus Jun-Aug strip, the seasonal storage value along the Henry Hub curve "
                    "(intrinsic value of a storage cycle, before costs)."),
    )
}


def _code(symbol: str, year: int, month: int) -> str:
    return f"{symbol}{MONTH_CODES[month - 1]}{year % 100:02d}"


def ticker(symbol: str, year: int, month: int) -> str:
    """Yahoo per-contract ticker. TTF is listed through its NYMEX mirror (root TTF)."""
    root = PRODUCTS[symbol].yahoo_root or symbol
    return f"{root}{MONTH_CODES[month - 1]}{year % 100:02d}.NYM"


def _live(symbol: str, asof: dt.date, n: int) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    y, m = asof.year, asof.month
    while len(out) < n:
        if (future_expiry(symbol, y, m) - asof).days >= MIN_DAYS_TO_EXPIRY:
            out.append((y, m))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def resolve(d: CalendarDef, asof: dt.date) -> list[tuple[Leg, int, int]]:
    """Map each leg to a (year, month) contract. Prompt legs ("M2") take the n-th live contract of their
    product; for a same-tenor regional pair, a leg of another product takes the first leg's month. Fixed
    month legs take the first anchor year in which every fixed leg is still live."""
    out: list[tuple[Leg, int, int]] = []
    first: tuple[int, int] | None = None
    for leg in d.legs:
        if isinstance(leg.month, str):
            if first is not None and leg.symbol != d.legs[0].symbol:
                out.append((leg, *first))
                continue
            y, m = _live(leg.symbol, asof, int(leg.month[1:]))[-1]
            first = first or (y, m)
            out.append((leg, y, m))
    if out:
        return out
    for anchor in range(asof.year, asof.year + 3):
        legs = [(leg, anchor + leg.year_offset, int(leg.month)) for leg in d.legs]
        if all((future_expiry(leg.symbol, y, m) - asof).days >= MIN_DAYS_TO_EXPIRY for leg, y, m in legs):
            return legs
    raise ValueError(f"no live contracts for {d.name}")


def label(d: CalendarDef, legs: list[tuple[Leg, int, int]]) -> str:
    codes = [_code(leg.symbol, y, m) for leg, y, m in legs]
    if len(codes) == 2:
        return f"{d.label} · {codes[0]}-{codes[1]}"
    return f"{d.label} · {codes[0]}…{codes[-1]}"


def compute(d: CalendarDef, closes: dict[str, pd.Series], asof: dt.date) -> pd.Series:
    """The spread's daily history from per-contract closes keyed by Yahoo ticker. Gallon products are
    converted to cents per gallon. Dates where any leg is missing after a short forward fill are dropped."""
    legs = resolve(d, asof)
    series = []
    for leg, y, m in legs:
        s = closes.get(ticker(leg.symbol, y, m))
        if s is None or s.dropna().empty:
            return pd.Series(dtype=float)
        scale = 100.0 if leg.symbol in GAL_PRODUCTS and d.unit == "c/gal" else 1.0
        series.append(leg.coef * scale * s.dropna())
    index = series[0].index
    for s in series[1:]:
        index = index.union(s.index)
    total = pd.Series(0.0, index=index)
    for s in series:
        total = total + s.reindex(index, method="ffill", tolerance=pd.Timedelta(days=MAX_FILL_DAYS))
    # keep only dates where every leg actually traded within the fill window and both legs had started
    start = max(s.index[0] for s in series)
    return total[total.index >= start].dropna()


def tickers(asof: dt.date) -> dict[str, list[str]]:
    """Yahoo tickers each calendar spread needs."""
    return {name: [ticker(leg.symbol, y, m) for leg, y, m in resolve(d, asof)] for name, d in CALENDARS.items()}


def frame(asof: dt.date, fetch) -> tuple[pd.DataFrame, dict[str, dict]]:
    """Compute every calendar spread. ``fetch(ticker) -> pd.Series`` returns a contract's closes (raise or
    return an empty series when unavailable). Returns the spreads frame and per-spread metadata (label with
    contract codes, unit, description, group, legs)."""
    need = tickers(asof)
    closes: dict[str, pd.Series] = {}
    for t in sorted({t for ts in need.values() for t in ts}):
        try:
            closes[t] = fetch(t)
        except Exception:  # noqa: BLE001 - an unlisted contract only drops its spreads
            closes[t] = pd.Series(dtype=float)
    out, meta = {}, {}
    for name, d in CALENDARS.items():
        s = compute(d, closes, asof)
        if len(s) < 30:
            continue
        legs = resolve(d, asof)
        out[name] = s
        meta[name] = {"label": label(d, legs), "unit": d.unit, "description": d.description, "group": d.group,
                      "legs": [{"contract": _code(leg.symbol, y, m), "coef": leg.coef} for leg, y, m in legs]}
    if not out:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="date")), meta
    df = pd.concat(out, axis=1).sort_index()
    df.index.name = "date"
    return df, meta
