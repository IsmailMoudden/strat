"""Glue between data and monitor: price panels and spread frames used by the app, CLI and AI tools."""
from __future__ import annotations

import logging

import pandas as pd

from energylab.contracts import PRODUCTS
from energylab.instruments import MarketSnapshot

log = logging.getLogger(__name__)

DEFAULT_SYMBOLS = ("CL", "BZ", "HO", "RB", "NG", "TTF")


def front_prices(symbols=DEFAULT_SYMBOLS, start: str = "2015-01-01") -> pd.DataFrame:
    """Front-month continuous closes, one column per lab symbol (missing sources are skipped with a warning)."""
    from energylab.data import yahoo

    cols = {}
    for s in symbols:
        try:
            cols[s] = yahoo.history(PRODUCTS[s].yahoo_continuous, start=start)["close"]
        except Exception as e:
            log.warning("no history for %s: %s", s, e)
    if not cols:
        return pd.DataFrame()
    df = pd.DataFrame(cols).sort_index()
    df.index.name = "date"
    return df


def eurusd(start: str = "2015-01-01") -> pd.Series | None:
    from energylab.data import yahoo

    try:
        return yahoo.history("EURUSD=X", start=start)["close"]
    except Exception as e:
        log.warning("no EURUSD: %s", e)
        return None


def spread_frame(start: str = "2015-01-01") -> pd.DataFrame:
    """Historical cracks / inter-commodity spreads in USD units from front-month continuous series."""
    from energylab.monitor import spreads

    prices = front_prices(start=start)
    if prices.empty:
        return prices
    return spreads.compute(prices, fx=eurusd(start))


def curve_spreads(snap: MarketSnapshot) -> pd.DataFrame:
    """Calendar spreads between consecutive contracts of each product in the snapshot."""
    rows = []
    for sym in PRODUCTS:
        codes = [c for c in snap.forwards if c[:-3] == sym]
        codes.sort(key=lambda c: (int(c[-2:]), "FGHJKMNQUVXZ".index(c[-3])))
        for a, b in zip(codes, codes[1:], strict=False):
            rows.append({"product": sym, "spread": f"{a}-{b}", "value": snap.forwards[a] - snap.forwards[b]})
    return pd.DataFrame(rows)


# Default smile when no option quotes exist: quadratic in k = ln(K/F)/sqrt(T) around the proxy ATM vol.
# Crude/products usually carry put skew; NG carries call skew (winter upside risk).
DEFAULT_SKEW = {"CL": -0.10, "BZ": -0.10, "HO": -0.08, "RB": -0.08, "NG": 0.08, "TTF": 0.08}
DEFAULT_CURVATURE = 0.25


def default_surfaces(snap: MarketSnapshot) -> dict:
    """One ParametricSurface per contract with a proxy ATM vol (keys = contract codes)."""
    from energylab.volsurface import ParametricSurface

    out = {}
    for code, vol in snap.atm_vols.items():
        if vol and vol > 0:
            out[code] = ParametricSurface(float(vol), skew=DEFAULT_SKEW.get(code[:-3], -0.08),
                                          curvature=DEFAULT_CURVATURE)
    return out
