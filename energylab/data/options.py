"""Listed ETF option chains (USO, UNG, XLE...) from Yahoo, used as a proxy for energy implied vols."""
from __future__ import annotations

import datetime as dt
import logging
import math

import pandas as pd
import yfinance as yf

from energylab.contracts import year_fraction
from energylab.data import store
from energylab.data._http import DataError
from energylab.data.yahoo import _retry
from energylab.pricing import implied_vol

log = logging.getLogger(__name__)

MAX_AGE = dt.timedelta(hours=1)
COLUMNS = ["expiry", "T", "strike", "kind", "bid", "ask", "mid", "last", "iv", "open_interest",
           "price_source", "spot", "asof"]


def build_chain(
    raw: pd.DataFrame, kind: str, expiry: dt.date, spot: float, asof: dt.date, rate: float = 0.04
) -> pd.DataFrame:
    """Turn one side of a yfinance option chain into lab columns. The price used for `iv` is the mid when
    bid and ask are both positive and uncrossed, else the last trade, else none (`price_source`). Yahoo's
    own impliedVolatility is ignored. IV assumes a forward of spot*exp(rate*T) (no dividends, European)."""
    T = year_fraction(asof, expiry)
    rows = []
    for rec in raw.to_dict("records"):
        strike = float(rec["strike"])
        bid, ask, last = (float(rec.get(k) or 0.0) for k in ("bid", "ask", "lastPrice"))
        bid, ask, last = (0.0 if math.isnan(x) else x for x in (bid, ask, last))
        mid = 0.5 * (bid + ask) if bid > 0 and ask >= bid else float("nan")
        if not math.isnan(mid):
            price, source = mid, "mid"
        elif last > 0:
            price, source = last, "last"
        else:
            price, source = float("nan"), "none"
        iv = float("nan")
        if source != "none":
            iv = implied_vol(price, spot * math.exp(rate * T), strike, T, rate, kind)
        oi = float(rec.get("openInterest") or 0.0)
        rows.append((pd.Timestamp(expiry), T, strike, kind, bid, ask, mid, last or float("nan"), iv,
                     0.0 if math.isnan(oi) else oi, source, spot, pd.Timestamp(asof)))
    return pd.DataFrame(rows, columns=COLUMNS)


def etf_option_chain(ticker: str, max_expiries: int = 8) -> pd.DataFrame:
    """Calls and puts for the nearest `max_expiries` unexpired expiries of an ETF. Outside US market hours
    Yahoo reports zero bid/ask, so prices fall back to (possibly old) last trades: check `price_source`."""
    ticker = ticker.upper()

    def fetch() -> pd.DataFrame:
        asof = dt.date.today()
        handle = yf.Ticker(ticker)
        px = _retry(f"spot {ticker}", lambda: handle.history(period="5d", auto_adjust=False, timeout=30))
        spot = float(px["Close"].dropna().iloc[-1])
        expiries = [e for e in (handle.options or []) if dt.date.fromisoformat(e) > asof][:max_expiries]
        frames = []
        for e in expiries:
            try:
                chain = handle.option_chain(e)
            except Exception as exc:  # yfinance raises many types; skip the bad expiry
                log.warning("option chain %s %s failed: %s", ticker, e, exc)
                continue
            for kind, side in (("call", chain.calls), ("put", chain.puts)):
                if len(side):
                    frames.append(build_chain(side, kind, dt.date.fromisoformat(e), spot, asof))
        if not frames:
            raise DataError(f"no option chain for {ticker}")
        return pd.concat(frames, ignore_index=True)

    return store.cached(f"options_{ticker}_{max_expiries}", fetch, MAX_AGE)
