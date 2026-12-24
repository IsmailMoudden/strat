"""Shared input cleaning for daily price series."""
from __future__ import annotations

import pandas as pd


def to_day(value) -> pd.Timestamp:
    """Any date-like -> naive midnight Timestamp."""
    ts = pd.Timestamp(value)
    if ts.tz is not None:
        ts = ts.tz_localize(None)
    return ts.normalize()


def clean_prices(prices: pd.Series | pd.DataFrame) -> pd.Series:
    """Sorted float series on a naive daily DatetimeIndex, NaNs dropped, last value kept per day.

    A DataFrame is accepted if it has a single column or a `close` column.
    """
    if isinstance(prices, pd.DataFrame):
        if "close" in prices.columns:
            prices = prices["close"]
        elif prices.shape[1] == 1:
            prices = prices.iloc[:, 0]
        else:
            raise ValueError("pass one price series (or a DataFrame with a 'close' column)")
    s = prices.astype(float).copy()
    idx = pd.DatetimeIndex(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    s = s.dropna().sort_index(kind="stable")
    return s[~s.index.duplicated(keep="last")]
