"""Geopolitical risk indexes of Caldara & Iacoviello: the AI-GPR daily file (LLM-scored newspaper coverage,
1960 onwards) with oil-specific sub-indexes (GPR_OIL, GPR_OIL_THREATS, GPR_OIL_ACTS and regional splits).
Source: https://www.matteoiacoviello.com/ai_gpr.html (free CSV, updated with a lag of a few weeks)."""
from __future__ import annotations

import datetime as dt
import io

import pandas as pd

from energylab.data import _http, store

AI_GPR_DAILY = "https://www.matteoiacoviello.com/ai_gpr_files/ai_gpr_data_daily.csv"
MAX_AGE = dt.timedelta(days=3)


def parse_csv(text: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text))
    if "Date" not in df.columns or df.shape[1] < 2:
        raise _http.DataError("AI-GPR: unexpected CSV layout")
    df.index = pd.DatetimeIndex(pd.to_datetime(df.pop("Date")), name="date")
    return df.apply(pd.to_numeric, errors="coerce").sort_index()


def ai_gpr_daily() -> pd.DataFrame:
    """Daily AI-GPR indexes indexed by article date. An article dated t can describe events of t-1 and is read
    during t: lag the index by one trading day before trading on it."""
    return store.cached("ai_gpr_daily", lambda: parse_csv(_http.get(AI_GPR_DAILY, timeout=60.0).text), MAX_AGE)
