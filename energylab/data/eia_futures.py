"""EIA daily NYMEX futures settlements by rank (contract 1 = front ... contract 4), from EIA's public history
tables. Coverage: CL from 1983, HO (No. 2 heating oil, ULSD after the 2013 respecification) from 1980/1994,
RB (RBOB) from October 2005. EIA stopped updating these tables in April 2024.

A rank is not a contract: contract 1 becomes the old contract 2 the day after an expiry. Use
`energylab.rolled` to turn ranks into per-contract series.
"""
from __future__ import annotations

import datetime as dt
import html
import re

import pandas as pd

from energylab.data import _http, store

MAX_AGE = dt.timedelta(days=30)  # history is frozen since 2024-04
RANKS = (1, 2, 3, 4)

_PAGES = {
    "CL": "https://www.eia.gov/dnav/pet/hist/RCLC{k}D.htm",
    "HO": "https://www.eia.gov/dnav/pet/hist/EER_EPD2F_PE{k}_Y35NY_DPGD.htm",
    "RB": "https://www.eia.gov/dnav/pet/hist/EER_EPMRR_PE{k}_Y35NY_DPGD.htm",
}
_ROW = re.compile(r"^(\d{4}) ([A-Z][a-z]{2})-\s*(\d+)")


def parse_daily(body: str, name: str) -> pd.Series:
    """Parse an EIA daily history table: one row per week ("2005 Oct-31 to Nov- 4"), then up to five
    Monday..Friday cells. Blank cells are non-trading days."""
    rows: dict[dt.date, float] = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S | re.I):
        cells = [
            html.unescape(re.sub(r"<[^>]*>", "", c)).replace("\xa0", " ").strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)
        ]
        if len(cells) < 2 or not (m := _ROW.match(cells[0])):
            continue
        start = dt.datetime.strptime(f"{m[1]} {m[2]} {int(m[3])}", "%Y %b %d").date()
        for j, value in enumerate(cells[1:6]):
            try:
                rows[start + dt.timedelta(days=j)] = float(value.replace(",", ""))
            except ValueError:
                continue
    if not rows:
        raise _http.DataError(f"EIA futures {name}: no observations")
    s = pd.Series(rows, name=name, dtype=float)
    s.index = pd.DatetimeIndex(pd.to_datetime(s.index), name="date")
    return s.sort_index()


def settlements(symbol: str) -> pd.DataFrame:
    """Daily settlements of contracts 1-4 for CL, HO or RB, columns c1..c4 (exchange units: USD/bbl for CL,
    USD/gal for HO and RB). Rows are trading days with at least the front settlement."""
    sym = symbol.upper()
    if sym not in _PAGES:
        raise KeyError(f"EIA futures settlements exist for {sorted(_PAGES)}, not {symbol!r}")

    def fetch() -> pd.DataFrame:
        cols = {}
        for k in RANKS:
            url = _PAGES[sym].format(k=k)
            cols[f"c{k}"] = parse_daily(_http.get(url, timeout=60.0).text, f"{sym} c{k}")
        df = pd.DataFrame(cols).sort_index()
        return df[df["c1"].notna()]

    return store.cached(f"eia_futures_{sym}", fetch, MAX_AGE)
