"""Yahoo Finance (delayed, unofficial) prices for energy futures, FX and ETFs, via yfinance."""
from __future__ import annotations

import datetime as dt
import logging
import time
from collections.abc import Callable

import pandas as pd
import yfinance as yf

from energylab.contracts import (
    PRODUCTS,
    contract_code,
    front_months,
    future_expiry,
    parse_contract,
    yahoo_contract_ticker,
)
from energylab.data import store
from energylab.data._http import RETRIES, DataError

log = logging.getLogger(__name__)

HISTORY_MAX_AGE = dt.timedelta(hours=4)
CURVE_MAX_AGE = dt.timedelta(hours=1)
PAST_CURVE_MAX_AGE = dt.timedelta(days=30)
STALE_QUOTE_DAYS = 10
_OHLCV = ["open", "high", "low", "close", "volume"]
CURVE_COLUMNS = ["contract", "year", "month", "expiry", "price", "price_date"]


def resolve_ticker(symbol_or_ticker: str) -> str:
    """Map a lab symbol ("CL"), lab contract code ("CLH27") or raw Yahoo ticker to a Yahoo ticker."""
    s = symbol_or_ticker.strip()
    up = s.upper()
    if up in PRODUCTS:
        return PRODUCTS[up].yahoo_continuous
    try:
        sym, year, month = parse_contract(up)
    except (ValueError, IndexError):
        return s
    if sym not in PRODUCTS:
        return s
    ticker = yahoo_contract_ticker(sym, year, month)
    if ticker is None:
        raise DataError(f"Yahoo has no per-contract ticker for {up}")
    return ticker


def _retry(what: str, call: Callable[[], pd.DataFrame]) -> pd.DataFrame:
    """Run a yfinance call, retrying exceptions and empty answers (yfinance swallows many errors)."""
    reason = "empty response"
    for attempt in range(RETRIES + 1):
        try:
            df = call()
            if df is not None and not df.empty:
                return df
        except Exception as e:  # yfinance raises a wide range of exception types
            reason = f"{type(e).__name__}: {e}"
        if attempt < RETRIES:
            time.sleep(2**attempt)
    raise DataError(f"Yahoo {what}: {reason}")


def _naive_dates(index: pd.Index) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)  # keep the exchange-local calendar date
    return idx.normalize().rename("date")


def history(symbol_or_ticker: str, start: str = "2015-01-01") -> pd.DataFrame:
    """Daily unadjusted OHLCV indexed by date. Lab symbols map to Yahoo's front-month continuous series,
    which is NOT roll-adjusted (roll dates show as price jumps). The last bar may be intraday."""
    ticker = resolve_ticker(symbol_or_ticker)

    def fetch() -> pd.DataFrame:
        raw = _retry(f"history {ticker}", lambda: yf.Ticker(ticker).history(start=start, auto_adjust=False, timeout=30))
        df = raw.rename(columns=str.lower).reindex(columns=_OHLCV).astype(float)
        df.index = _naive_dates(raw.index)
        df = df.dropna(subset=["close"]).sort_index()
        df = df[~df.index.duplicated(keep="last")]
        if df.empty:
            raise DataError(f"Yahoo history {ticker}: no closing prices")
        return df

    return store.cached(f"yahoo_history_{ticker}_{start}", fetch, HISTORY_MAX_AGE)


def contract_history(contract: str, start: str = "2015-01-01") -> pd.DataFrame:
    """Daily OHLCV of one futures contract (lab code, e.g. "CLH27"). Yahoo only serves live contracts;
    raises DataError for TTF and for contracts it no longer lists."""
    sym, year, month = parse_contract(contract)
    return history(contract_code(sym, year, month), start=start)


def _last_closes(tickers: list[str], asof: dt.date) -> dict[str, tuple[float, pd.Timestamp]]:
    """Last close on or before `asof` for each ticker, ignoring quotes older than STALE_QUOTE_DAYS."""
    start = asof - dt.timedelta(days=STALE_QUOTE_DAYS)

    def call() -> pd.DataFrame:
        return yf.download(
            tickers, start=start.isoformat(), end=(asof + dt.timedelta(days=1)).isoformat(),
            auto_adjust=False, progress=False, group_by="ticker", timeout=30,
        )

    raw = _retry(f"curve {tickers[0]}..", call)
    out: dict[str, tuple[float, pd.Timestamp]] = {}
    for ticker in tickers:
        if isinstance(raw.columns, pd.MultiIndex):
            if ticker not in raw.columns.get_level_values(0):
                continue
            close = raw[ticker]["Close"]
        else:
            close = raw["Close"]
        close = pd.Series(close.to_numpy(dtype=float), index=_naive_dates(close.index)).dropna()
        close = close[(close.index >= pd.Timestamp(start)) & (close.index <= pd.Timestamp(asof))].sort_index()
        if len(close):
            out[ticker] = (float(close.iloc[-1]), close.index[-1])
    return out


def curve(symbol: str, asof: dt.date | None = None, n: int = 12) -> pd.DataFrame:
    """Futures curve: one row per unexpired delivery month among the next `n` (columns contract, year,
    month, expiry, price, price_date). Months without a recent Yahoo quote are omitted. For products
    without per-contract tickers (TTF) only the continuous front price is returned, labelled as the nearest
    month; `df.attrs["notes"]` records all such caveats."""
    sym = symbol.upper()
    today = dt.date.today()
    day = asof or today
    months = front_months(sym, day, n)
    product = PRODUCTS[sym]
    front_only = product.yahoo_root is None
    if front_only:
        months = months[:1]

    def fetch() -> pd.DataFrame:
        if front_only:
            tickers = [product.yahoo_continuous]
        else:
            tickers = [yahoo_contract_ticker(sym, y, m) for y, m in months]
        closes = _last_closes(tickers, day)
        rows = []
        for i, (y, m) in enumerate(months):
            quote = closes.get(tickers[i])
            if quote is None:
                log.info("no Yahoo quote for %s", contract_code(sym, y, m))
                continue
            rows.append((contract_code(sym, y, m), y, m, pd.Timestamp(future_expiry(sym, y, m)), *quote))
        if not rows:
            raise DataError(f"Yahoo curve {sym}: no quotes as of {day}")
        return pd.DataFrame(rows, columns=CURVE_COLUMNS)

    key = "latest" if asof is None or asof == today else asof.isoformat()
    max_age = CURVE_MAX_AGE if day >= today else PAST_CURVE_MAX_AGE
    df = store.cached(f"yahoo_curve_{sym}_{key}_{n}", fetch, max_age)
    df = df[df["expiry"] >= pd.Timestamp(day)].reset_index(drop=True)  # a stale cache may hold expired months
    notes = []
    if front_only:
        notes.append(
            f"{sym}: no per-contract tickers on Yahoo; only the continuous front price "
            f"({product.yahoo_continuous}) is shown, labelled as the nearest unexpired month"
        )
    else:
        have = set(df["contract"])
        missing = [c for c in (contract_code(sym, y, m) for y, m in months) if c not in have]
        if missing:
            notes.append(f"{sym}: no Yahoo quote for {', '.join(missing)}")
    df.attrs["notes"] = notes
    return df
