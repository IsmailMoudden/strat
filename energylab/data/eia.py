"""EIA weekly petroleum and natural-gas series: API v2 with EIA_API_KEY, public HTML tables otherwise."""
from __future__ import annotations

import datetime as dt
import html
import logging
import os
import re

import pandas as pd

from energylab.data import _http, store

log = logging.getLogger(__name__)

MAX_AGE = dt.timedelta(hours=12)
API_URL = "https://api.eia.gov/v2/seriesid/{}"

SERIES: dict[str, str] = {
    "crude_stocks": "WCESTUS1",  # commercial crude excl. SPR, kbbl
    "cushing_stocks": "W_EPC0_SAX_YCUOK_MBBL",
    "gasoline_stocks": "WGTSTUS1",
    "distillate_stocks": "WDISTUS1",
    "refinery_utilization": "WPULEUS3",  # %
    "crude_production": "WCRFPUS2",  # kbbl/d
    "ng_storage": "NW2_EPG0_SWO_R48_BCF",  # lower-48 working gas, Bcf
}


def _split_id(series_id: str) -> tuple[str, str]:
    """Accept "WCESTUS1", "PET.WCESTUS1.W" or an alias in SERIES; return (dataset, code)."""
    code = SERIES.get(series_id, series_id).upper()
    parts = code.split(".")
    if len(parts) == 3:
        return parts[0], parts[1]
    return ("NG" if code.startswith("NW2_") else "PET"), code


def _to_series(rows: dict[dt.date, float], name: str) -> pd.Series:
    if not rows:
        raise _http.DataError(f"EIA {name}: no observations")
    s = pd.Series(rows, name=name, dtype=float)
    s.index = pd.DatetimeIndex(pd.to_datetime(s.index), name="date")
    return s.sort_index()


def parse_api(payload: dict, name: str) -> pd.Series:
    """Parse an API v2 /seriesid JSON response."""
    rows = {}
    for row in payload.get("response", {}).get("data", []):
        if row.get("value") is not None:
            rows[dt.date.fromisoformat(row["period"])] = float(row["value"])
    return _to_series(rows, name)


def parse_html(body: str, name: str) -> pd.Series:
    """Parse the "weekly history" HTML table: one row per year-month, then (MM/DD, value) cell pairs."""
    rows: dict[dt.date, float] = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S | re.I):
        cells = [
            html.unescape(re.sub(r"<[^>]*>", "", c)).replace("\xa0", " ").strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)
        ]
        if not cells or not (label := re.match(r"^(\d{4})-[A-Z][a-z]{2}$", cells[0])):
            continue
        for day, value in zip(cells[1::2], cells[2::2], strict=False):
            if not (md := re.match(r"^(\d{2})/(\d{2})$", day)):
                continue
            try:
                rows[dt.date(int(label[1]), int(md[1]), int(md[2]))] = float(value.replace(",", ""))
            except ValueError:
                continue
    return _to_series(rows, name)


def _html_url(dataset: str, code: str) -> str:
    if dataset == "NG":
        return f"https://www.eia.gov/dnav/ng/hist/{code.lower()}w.htm"
    return f"https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s={code}&f=W"


def weekly(series_id: str) -> pd.Series:
    """Weekly EIA series indexed by week-ending date (published several days later: lag it in backtests).
    `series_id` is an EIA code or a key of SERIES. Uses API v2 when EIA_API_KEY is set."""
    dataset, code = _split_id(series_id)

    def fetch() -> pd.DataFrame:
        key = os.environ.get("EIA_API_KEY")
        if key:
            try:
                resp = _http.get(API_URL.format(f"{dataset}.{code}.W"), {"api_key": key})
                return parse_api(resp.json(), code).to_frame()
            except (_http.DataError, ValueError, KeyError) as e:
                log.warning("EIA API failed for %s (%s); trying the HTML table", code, _http.redact(str(e)))
        return parse_html(_http.get(_html_url(dataset, code), timeout=60.0).text, code).to_frame()

    return store.cached(f"eia_{dataset}_{code}", fetch, MAX_AGE)[code]
