"""Product specifications, month codes, approximate expiry calendars and data tickers.

Expiry rules are simplified approximations of exchange rules (no holiday calendar).
They are good enough for research time-to-expiry, not for operational use.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

MONTH_CODES = "FGHJKMNQUVXZ"


@dataclass(frozen=True)
class Product:
    symbol: str            # lab symbol, e.g. "CL"
    name: str
    exchange: str
    unit: str              # quote unit
    multiplier: float      # quote units per lot (P&L per 1.0 price move per lot)
    currency: str
    yahoo_root: str | None  # per-contract Yahoo root (e.g. "CL" -> CLH27.NYM); None if unavailable
    yahoo_continuous: str   # front-month continuous ticker
    to_usd_bbl: float | None = None  # factor converting quote to USD/bbl (for cracks)


PRODUCTS: dict[str, Product] = {
    "CL": Product("CL", "WTI Crude (NYMEX)", "NYMEX", "USD/bbl", 1000, "USD", "CL", "CL=F", 1.0),
    "BZ": Product("BZ", "Brent Crude (NYMEX BZ)", "NYMEX", "USD/bbl", 1000, "USD", "BZ", "BZ=F", 1.0),
    "HO": Product("HO", "NY Harbor ULSD", "NYMEX", "USD/gal", 42000, "USD", "HO", "HO=F", 42.0),
    "RB": Product("RB", "RBOB Gasoline", "NYMEX", "USD/gal", 42000, "USD", "RB", "RB=F", 42.0),
    "NG": Product("NG", "Henry Hub Natural Gas", "NYMEX", "USD/MMBtu", 10000, "USD", "NG", "NG=F"),
    # ICE Endex TTF quoted EUR/MWh; lot = 1 MW x hours in month (~730 MWh used as an average).
    "TTF": Product("TTF", "Dutch TTF Gas (ICE Endex)", "ICE", "EUR/MWh", 730, "EUR", None, "TTF=F"),
}

# 1 MWh = 3.412142 MMBtu
MWH_TO_MMBTU = 3.412142


def get_product(symbol: str) -> Product:
    try:
        return PRODUCTS[symbol.upper()]
    except KeyError as e:
        raise KeyError(f"Unknown product {symbol!r}; known: {sorted(PRODUCTS)}") from e


def contract_code(symbol: str, year: int, month: int) -> str:
    """Lab contract code, e.g. ("CL", 2027, 3) -> "CLH27"."""
    return f"{symbol.upper()}{MONTH_CODES[month - 1]}{year % 100:02d}"


def parse_contract(code: str) -> tuple[str, int, int]:
    """"CLH27" -> ("CL", 2027, 3)."""
    code = code.upper().strip()
    sym, m, yy = code[:-3], code[-3], int(code[-2:])
    return sym, 2000 + yy, MONTH_CODES.index(m) + 1


def yahoo_contract_ticker(symbol: str, year: int, month: int) -> str | None:
    p = get_product(symbol)
    if p.yahoo_root is None:
        return None
    return f"{p.yahoo_root}{MONTH_CODES[month - 1]}{year % 100:02d}.NYM"


def _business_days_back(d: dt.date, n: int) -> dt.date:
    while n > 0:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def _last_business_day(year: int, month: int) -> dt.date:
    d = dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def future_expiry(symbol: str, year: int, month: int) -> dt.date:
    """Approximate last trading day of the futures contract for delivery (year, month)."""
    s = symbol.upper()
    py, pm = (year - 1, 12) if month == 1 else (year, month - 1)
    if s == "CL":  # 3 business days before the 25th of the prior month
        d = dt.date(py, pm, 25)
        if d.weekday() >= 5:
            d = _business_days_back(d, 1)
        return _business_days_back(d, 3)
    if s == "BZ":  # last business day of the second month preceding delivery
        py2, pm2 = (py - 1, 12) if pm == 1 else (py, pm - 1)
        return _last_business_day(py2, pm2)
    if s in ("HO", "RB"):  # last business day of prior month
        return _last_business_day(py, pm)
    if s == "NG":  # 3 business days before first day of delivery month
        return _business_days_back(dt.date(year, month, 1), 3)
    if s == "TTF":  # 2 business days before first day of delivery month
        return _business_days_back(dt.date(year, month, 1), 2)
    raise KeyError(s)


def option_expiry(symbol: str, year: int, month: int) -> dt.date:
    """Approximate expiry of the monthly option on the (year, month) future."""
    s = symbol.upper()
    fx = future_expiry(s, year, month)
    # CL/LO, NG/LNE: 1 business day before the future; BZ, HO, RB, TTF: simplified to 3 business days.
    return _business_days_back(fx, 1 if s in ("CL", "NG") else 3)


def front_months(symbol: str, asof: dt.date, n: int = 12) -> list[tuple[int, int]]:
    """Next n listed delivery months whose futures have not expired as of `asof`."""
    out: list[tuple[int, int]] = []
    y, m = asof.year, asof.month
    while len(out) < n:
        if future_expiry(symbol, y, m) >= asof:
            out.append((y, m))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def year_fraction(start: dt.date, end: dt.date) -> float:
    """ACT/365 year fraction, floored at 0."""
    return max((end - start).days, 0) / 365.0
