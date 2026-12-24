"""FRED daily series through the keyless fredgraph.csv endpoint."""
from __future__ import annotations

import datetime as dt
import io

import pandas as pd

from energylab.data import _http, store

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
MAX_AGE = dt.timedelta(hours=12)


def parse_csv(text: str, series_id: str) -> pd.Series:
    """Parse a fredgraph.csv body (date column, value column, "." or blank for missing)."""
    df = pd.read_csv(io.StringIO(text), na_values=["."])
    if df.shape[1] < 2 or "date" not in str(df.columns[0]).lower():
        raise _http.DataError(f"FRED {series_id}: unexpected response")
    s = pd.Series(
        pd.to_numeric(df.iloc[:, 1], errors="coerce").to_numpy(dtype=float),
        index=pd.DatetimeIndex(pd.to_datetime(df.iloc[:, 0]), name="date"),
        name=series_id,
    ).dropna().sort_index()
    if s.empty:
        raise _http.DataError(f"FRED {series_id}: no observations")
    return s


def series(series_id: str, start: str = "2015-01-01") -> pd.Series:
    """One FRED series from `start`, indexed by observation date (not publication date)."""

    def fetch() -> pd.DataFrame:
        resp = _http.get(URL, {"id": series_id, "cosd": start}, timeout=60.0)
        return parse_csv(resp.text, series_id).to_frame()

    return store.cached(f"fred_{series_id}_{start}", fetch, MAX_AGE)[series_id]
