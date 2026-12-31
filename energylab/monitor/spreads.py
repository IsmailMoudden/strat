"""Energy spread definitions and their computation from front/deferred price series."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from energylab.contracts import MWH_TO_MMBTU, PRODUCTS

MAX_FILL_DAYS = 3  # calendar days a leg (or FX fixing) may be carried forward over a holiday mismatch


@dataclass(frozen=True)
class SpreadDef:
    """A linear spread: sum of ``coefficient * price[column]``. Legs quoted in EUR (per ``contracts.PRODUCTS``)
    are additionally converted to USD with the EURUSD series before the coefficient is applied."""

    name: str
    label: str
    legs: dict[str, float]
    unit: str
    description: str
    group: str = "Cracks"


_HO = PRODUCTS["HO"].to_usd_bbl
_RB = PRODUCTS["RB"].to_usd_bbl

# Thermal parity: one barrel of crude carries about 5.8 MMBtu.
BBL_TO_MMBTU = 5.8

SPREADS: dict[str, SpreadDef] = {
    d.name: d
    for d in (
        SpreadDef("crack_321", "3-2-1 crack", {"RB": 2 * _RB / 3, "HO": _HO / 3, "CL": -1.0}, "USD/bbl",
                  "Refining margin proxy: 2 bbl gasoline + 1 bbl ULSD per 3 bbl WTI, per bbl of crude."),
        SpreadDef("crack_211", "2-1-1 crack", {"RB": _RB / 2, "HO": _HO / 2, "CL": -1.0}, "USD/bbl",
                  "Balanced refinery yield: 1 bbl gasoline + 1 bbl ULSD per 2 bbl WTI, per bbl of crude."),
        SpreadDef("ho_crack", "Heating oil crack", {"HO": _HO, "CL": -1.0}, "USD/bbl",
                  "NY Harbor ULSD minus WTI."),
        SpreadDef("rb_crack", "Gasoline crack", {"RB": _RB, "CL": -1.0}, "USD/bbl",
                  "RBOB gasoline minus WTI."),
        SpreadDef("ho_brent", "ULSD - Brent crack", {"HO": _HO, "BZ": -1.0}, "USD/bbl",
                  "NY Harbor ULSD against waterborne Brent: the margin of an Atlantic basin diesel refiner."),
        SpreadDef("rb_brent", "RBOB - Brent crack", {"RB": _RB, "BZ": -1.0}, "USD/bbl",
                  "RBOB against Brent: the margin on European gasoline cargoes sold into New York."),
        SpreadDef("ho_rb", "Diesel - gasoline", {"HO": _HO, "RB": -_RB}, "USD/bbl",
                  "ULSD minus RBOB, the 'heat-gas' product spread: winter distillate demand against summer "
                  "driving season.", "Products"),
        SpreadDef("brent_wti", "Brent - WTI", {"BZ": 1.0, "CL": -1.0}, "USD/bbl",
                  "Atlantic basin crude differential (US export arbitrage). Front months roll on different "
                  "dates, so roll days add noise: see the same-tenor version under calendar spreads.", "Regional"),
        SpreadDef("ttf_hh", "TTF - Henry Hub", {"TTF": 1.0 / MWH_TO_MMBTU, "NG": -1.0}, "USD/MMBtu",
                  "European minus US gas price, TTF converted from EUR/MWh: the gross US LNG export margin "
                  "before liquefaction and shipping.", "Regional"),
        SpreadDef("ttf_brent", "TTF - Brent parity", {"TTF": 1.0 / MWH_TO_MMBTU, "BZ": -1.0 / BBL_TO_MMBTU},
                  "USD/MMBtu",
                  "European gas against Brent on a thermal basis (Brent / 5.8): gas above zero is priced "
                  "above oil-indexed parity.", "Inter-commodity"),
        SpreadDef("ng_wti", "Henry Hub - WTI parity", {"NG": 1.0, "CL": -1.0 / BBL_TO_MMBTU}, "USD/MMBtu",
                  "US gas against WTI on a thermal basis (WTI / 5.8). Persistently negative since the shale "
                  "boom; changes in the gap show oil-gas decoupling.", "Inter-commodity"),
        SpreadDef("cl_m1m2", "WTI M1-M2", {"CL1": 1.0, "CL2": -1.0}, "USD/bbl",
                  "Prompt WTI calendar spread; positive means backwardation.", "Calendar"),
        SpreadDef("ng_m1m2", "Henry Hub M1-M2", {"NG1": 1.0, "NG2": -1.0}, "USD/MMBtu",
                  "Prompt natural gas calendar spread; positive means backwardation.", "Calendar"),
    )
}


def _is_eur(column: str) -> bool:
    product = PRODUCTS.get(column)
    return product is not None and product.currency == "EUR"


def _fill(series: pd.Series, index: pd.DatetimeIndex) -> pd.Series:
    """Align ``series`` on ``index``, carrying a value forward at most ``MAX_FILL_DAYS`` calendar days."""
    s = series.dropna().sort_index()
    return s.reindex(index, method="ffill", tolerance=pd.Timedelta(days=MAX_FILL_DAYS))


def compute(prices: pd.DataFrame, fx: pd.Series | None = None) -> pd.DataFrame:
    """Compute every spread in ``SPREADS`` whose inputs exist. ``prices`` has one column per ticker (``CL``,
    ``BZ``, ``HO``, ``RB``, ``NG``, ``TTF``, optionally ``CL1``/``CL2``/``NG1``/``NG2``) in native quote units;
    ``fx`` is EURUSD (USD per EUR), required for ``ttf_hh``. Within a spread, legs are aligned on the union of
    their dates and a missing value is forward-filled for at most 3 calendar days (holiday mismatches); dates
    where any leg is still missing are NaN. Spreads keep their own history, so a short series (e.g. TTF) does
    not truncate the others. Continuous front-month inputs contain roll gaps."""
    out: dict[str, pd.Series] = {}
    for name, spread in SPREADS.items():
        if any(c not in prices.columns or prices[c].notna().sum() == 0 for c in spread.legs):
            continue
        needs_fx = any(_is_eur(c) for c in spread.legs)
        if needs_fx and (fx is None or fx.notna().sum() == 0):
            continue
        # FX dates do not define the calendar: only exchange price dates do.
        index = prices[list(spread.legs)].dropna(how="all").index.sort_values()
        total = pd.Series(0.0, index=index)
        for column, coefficient in spread.legs.items():
            leg = _fill(prices[column], index)
            if _is_eur(column):
                leg = leg * _fill(fx, index)
            total = total + coefficient * leg
        total = total.dropna()
        if not total.empty:
            out[name] = total
    if not out:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="date"))
    frame = pd.concat(out, axis=1).sort_index()
    frame.index.name = "date"
    return frame
