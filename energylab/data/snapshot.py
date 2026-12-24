"""Build a MarketSnapshot from free data: Yahoo forwards plus clearly labelled proxy ATM vols."""
from __future__ import annotations

import datetime as dt
import logging
import math

import numpy as np
import pandas as pd

from energylab.contracts import option_expiry, year_fraction
from energylab.data import options, yahoo
from energylab.data._http import DataError
from energylab.instruments import MarketSnapshot

log = logging.getLogger(__name__)

HAR_WEIGHTS = {22: 0.5, 66: 0.3, 252: 0.2}
DEFAULT_IV_RV = 1.10
TERM_DECAY_YEARS = 1.0
ETF_PROXIES = {"CL": "USO", "NG": "UNG"}
HISTORY_START = "2015-01-01"


def log_returns(close: pd.Series) -> pd.Series:
    """Daily log returns, dropping any step that touches a non-positive price (e.g. WTI in April 2020)."""
    c = close.dropna()
    c = c.where(c > 0)
    return np.log(c / c.shift(1)).dropna()


def realized_vol(returns: pd.Series, window: int | None = None) -> float:
    """Annualised zero-mean realized vol of the last `window` returns (all of them if None)."""
    r = returns if window is None else returns.iloc[-window:]
    return float(math.sqrt(252.0 * float((r**2).mean())))


def har_lite_vol(returns: pd.Series) -> float:
    """Blend 0.5*RV22 + 0.3*RV66 + 0.2*RV252 (a window longer than the data uses all of it)."""
    return sum(weight * realized_vol(returns, window) for window, weight in HAR_WEIGHTS.items())


def term_vol(front: float, long_run: float, dT: float, tau: float = TERM_DECAY_YEARS) -> float:
    """Vol `dT` years past the front contract: exponential decay from the front vol to the long-run vol."""
    return long_run + (front - long_run) * math.exp(-max(dT, 0.0) / tau)


def etf_atm_vols(chain: pd.DataFrame, band: float = 0.03) -> pd.Series:
    """Median near-the-money IV per expiry (index = T), using two-sided quotes only."""
    near = chain[(chain["price_source"] == "mid") & ((chain["strike"] / chain["spot"] - 1).abs() <= band)]
    return near.dropna(subset=["iv"]).groupby("T")["iv"].median().sort_index()


def market_snapshot(
    symbols: list[str],
    asof: dt.date | None = None,
    *,
    iv_rv_ratio: float = DEFAULT_IV_RV,
    n: int = 12,
    rate: float = 0.04,
    etf_proxy: bool = False,
) -> MarketSnapshot:
    """Forwards from `yahoo.curve` and proxy ATM vols for the next `n` contracts of each symbol. Vols are
    NOT market implied: HAR-lite realized vol of the front continuous series (data up to `asof` only) times
    `iv_rv_ratio`, decaying toward long-run vol for later contracts; with `etf_proxy=True`, contracts inside
    the ETF's expiry range take USO/UNG ATM implied vol instead. Every proxy choice is listed in `notes`."""
    day = asof or dt.date.today()
    forwards: dict[str, float] = {}
    vols: dict[str, float] = {}
    notes = [
        "Prices: Yahoo Finance, free and delayed; not exchange settlements.",
        f"Vols are proxies, not market implied: (0.5*RV22 + 0.3*RV66 + 0.2*RV252) x IV/RV ratio {iv_rv_ratio:.2f} "
        f"for the front contract, decaying to long-run RV x ratio with time constant {TERM_DECAY_YEARS:g}y.",
        "Realized vol uses the unadjusted front continuous series, so roll gaps inflate it somewhat.",
        f"Discount rate {rate:.2%} is an assumption.",
    ]
    for symbol in dict.fromkeys(s.upper() for s in symbols):
        try:
            curve = yahoo.curve(symbol, asof=asof, n=n)
        except DataError as e:
            log.warning("no curve for %s: %s", symbol, e)
            notes.append(f"{symbol}: no forwards ({e})")
            continue
        if curve.empty:
            notes.append(f"{symbol}: no unexpired contracts with a quote")
            continue
        notes += curve.attrs.get("notes", [])
        forwards.update(zip(curve["contract"], curve["price"].astype(float), strict=True))
        last_quote = curve["price_date"].max().date()
        if last_quote != day:
            notes.append(f"{symbol}: latest price is from {last_quote}, not {day}")

        try:
            close = yahoo.history(symbol, start=HISTORY_START)["close"]
        except DataError as e:
            notes.append(f"{symbol}: no vols, price history unavailable ({e})")
            continue
        returns = log_returns(close[close.index <= pd.Timestamp(day)])
        if len(returns) < 22:
            notes.append(f"{symbol}: no vols, only {len(returns)} daily returns (need 22)")
            continue
        if len(returns) < max(HAR_WEIGHTS):
            notes.append(f"{symbol}: only {len(returns)} returns; longer RV windows are truncated")
        blend, long_rv = har_lite_vol(returns), realized_vol(returns)
        front, long_run = blend * iv_rv_ratio, long_rv * iv_rv_ratio
        notes.append(f"{symbol}: blended RV {blend:.1%}, long-run RV {long_rv:.1%} -> front proxy vol {front:.1%}")

        t_exp = {
            r.contract: year_fraction(day, option_expiry(symbol, int(r.year), int(r.month)))
            for r in curve.itertuples()
        }
        t0 = min(t_exp.values())
        for contract, T in t_exp.items():
            vols[contract] = term_vol(front, long_run, T - t0)
        if etf_proxy:
            _apply_etf_proxy(symbol, asof, day, t_exp, vols, notes)
    if not forwards:
        raise DataError("no market data for any requested symbol: " + "; ".join(notes[4:]))
    return MarketSnapshot(
        asof=day, forwards=forwards, atm_vols=vols, rate=rate,
        source="yahoo (delayed) forwards + realized-vol proxy vols", notes=notes,
    )


def _apply_etf_proxy(
    symbol: str, asof: dt.date | None, day: dt.date, t_exp: dict[str, float], vols: dict[str, float], notes: list[str]
) -> None:
    """Override vols with ETF ATM implied vol where possible (current date only, no extrapolation)."""
    ticker = ETF_PROXIES.get(symbol)
    if ticker is None:
        return
    if asof is not None and asof != dt.date.today():
        notes.append(f"{symbol}: ETF proxy skipped, option chains are only available for today")
        return
    try:
        atm = etf_atm_vols(options.etf_option_chain(ticker))
    except DataError as e:
        notes.append(f"{symbol}: {ticker} chain unavailable ({e}); kept realized-vol proxy")
        return
    used = [c for c, T in t_exp.items() if len(atm) and atm.index[0] <= T <= atm.index[-1]]
    for contract in used:
        vols[contract] = float(np.interp(t_exp[contract], atm.index.to_numpy(), atm.to_numpy()))
    if used:
        notes.append(f"{symbol}: {', '.join(used)} use {ticker} ETF ATM implied vol (proxy for futures options)")
    else:
        notes.append(f"{symbol}: no usable {ticker} two-sided ATM quotes for these expiries; kept realized-vol proxy")
