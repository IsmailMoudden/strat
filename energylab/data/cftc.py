"""CFTC disaggregated Commitments of Traders (futures only), public zip files."""
from __future__ import annotations

import csv
import datetime as dt
import io
import logging
import zipfile

import pandas as pd

from energylab.data import _http, store

log = logging.getLogger(__name__)

HISTORY_URL = "https://www.cftc.gov/files/dea/history/fut_disagg_txt_{year}.zip"
CURRENT_URL = "https://www.cftc.gov/dea/newcot/f_disagg.txt"

# lab symbol -> CFTC contract market code (NYMEX): WTI-PHYSICAL, NAT GAS NYME, NY HARBOR ULSD,
# GASOLINE RBOB, BRENT LAST DAY. TTF is an ICE Endex contract and is not in CFTC data.
CODES = {"CL": "067651", "NG": "023651", "HO": "022651", "RB": "111659", "BZ": "06765T"}

# output column -> (history CSV header, position in the headerless current-week file)
_FIELDS = {
    "open_interest": ("Open_Interest_All", 7),
    "prod_long": ("Prod_Merc_Positions_Long_All", 8),
    "prod_short": ("Prod_Merc_Positions_Short_All", 9),
    "swap_long": ("Swap_Positions_Long_All", 10),
    "swap_short": ("Swap__Positions_Short_All", 11),
    "swap_spread": ("Swap__Positions_Spread_All", 12),
    "mm_long": ("M_Money_Positions_Long_All", 13),
    "mm_short": ("M_Money_Positions_Short_All", 14),
    "mm_spread": ("M_Money_Positions_Spread_All", 15),
    "other_long": ("Other_Rept_Positions_Long_All", 16),
    "other_short": ("Other_Rept_Positions_Short_All", 17),
    "nonrept_long": ("NonRept_Positions_Long_All", 21),
    "nonrept_short": ("NonRept_Positions_Short_All", 22),
}
_DATE_HEADER, _DATE_POS = "Report_Date_as_YYYY-MM-DD", 2
_CODE_HEADER, _CODE_POS = "CFTC_Contract_Market_Code", 3


def parse(text: str, header: bool = True) -> pd.DataFrame:
    """Parse a disaggregated futures-only file into one row per (date, code) for the lab's energy markets.
    `header=False` reads the current-week file, which has no header line."""
    reader = csv.reader(io.StringIO(text), skipinitialspace=True)
    pos = {name: i for name, (_, i) in _FIELDS.items()}
    date_pos, code_pos = _DATE_POS, _CODE_POS
    if header:
        cols = {c.strip(): i for i, c in enumerate(next(reader))}
        try:
            pos = {name: cols[h] for name, (h, _) in _FIELDS.items()}
            date_pos, code_pos = cols[_DATE_HEADER], cols[_CODE_HEADER]
        except KeyError as e:
            raise _http.DataError(f"CFTC file lacks column {e}") from e
    wanted = set(CODES.values())
    rows = []
    for r in reader:
        if len(r) <= code_pos or r[code_pos].strip() not in wanted:
            continue
        values = {name: pd.to_numeric(r[i].strip(), errors="coerce") for name, i in pos.items()}
        rows.append({"date": pd.Timestamp(r[date_pos].strip()), "code": r[code_pos].strip(), **values})
    if not rows:
        raise _http.DataError("CFTC file has no energy rows")
    df = pd.DataFrame(rows).set_index("date").sort_index()
    return df.astype({name: float for name in _FIELDS})


def _year(year: int) -> pd.DataFrame:
    def fetch() -> pd.DataFrame:
        resp = _http.get(HISTORY_URL.format(year=year), timeout=90.0)
        try:
            with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
                text = z.read(z.namelist()[0]).decode("latin-1")
        except (zipfile.BadZipFile, IndexError) as e:
            raise _http.DataError(f"CFTC {year}: bad zip file") from e
        return parse(text)

    max_age = dt.timedelta(days=1 if year >= dt.date.today().year else 30)
    return store.cached(f"cftc_disagg_{year}", fetch, max_age)


def _current_week() -> pd.DataFrame:
    def fetch() -> pd.DataFrame:
        return parse(_http.get(CURRENT_URL, timeout=60.0).text, header=False)

    return store.cached("cftc_disagg_current", fetch, dt.timedelta(days=1))


def cot(symbol: str, years: int = 5) -> pd.DataFrame:
    """Weekly positioning for `symbol` over the last `years` years, in contracts, indexed by the Tuesday
    position date. `release_date` (the following Friday, approximate: holidays can delay it) is when it became
    public: use it, not the index, in backtests."""
    sym = symbol.upper()
    if sym not in CODES:
        raise _http.DataError(f"no CFTC market for {symbol!r}; available: {sorted(CODES)}")
    today = dt.date.today()
    frames, errors = [], []
    for year in range(today.year - years, today.year + 1):
        try:
            frames.append(_year(year))
        except _http.DataError as e:
            log.warning("CFTC %s unavailable: %s", year, e)
            errors.append(str(e))
            if year == today.year:  # e.g. early January, before the new yearly file exists
                try:
                    frames.append(_current_week())
                except _http.DataError as e2:
                    log.warning("CFTC current week unavailable: %s", e2)
    if not frames:
        raise _http.DataError(f"CFTC: no data ({errors[-1] if errors else 'nothing requested'})")
    df = pd.concat(frames)
    df = df[(df["code"] == CODES[sym]) & (df.index >= pd.Timestamp(today) - pd.DateOffset(years=years))]
    df = df[~df.index.duplicated(keep="last")].sort_index().drop(columns="code")
    if df.empty:
        raise _http.DataError(f"CFTC: no rows for {sym}")
    for group in ("mm", "prod", "swap", "other", "nonrept"):
        df[f"{group}_net"] = df[f"{group}_long"] - df[f"{group}_short"]
    df["mm_net_pct_oi"] = df["mm_net"] / df["open_interest"]
    df["release_date"] = df.index + pd.to_timedelta((4 - df.index.day_of_week) % 7, unit="D")
    return df
