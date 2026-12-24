"""Energy headlines from the GDELT DOC API and a few public RSS feeds."""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor

import feedparser
import pandas as pd

from energylab.data import _http, store

log = logging.getLogger(__name__)

GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
FEEDS = {
    "oilprice.com": "https://oilprice.com/rss/main",
    "CNBC Energy": "https://www.cnbc.com/id/19836768/device/rss/rss.html",
    "Hellenic Shipping News": "https://www.hellenicshippingnews.com/category/oil-energy/feed/",
    "Offshore Technology": "https://www.offshore-technology.com/feed/",
    "EIA Today in Energy": "https://www.eia.gov/rss/todayinenergy.xml",  # often answers 403
}
MAX_AGE = dt.timedelta(minutes=30)
COLUMNS = ["published", "source", "title", "url", "summary"]
_STOPWORDS = {"and", "or", "not", "the"}


def _empty() -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype="datetime64[us]" if c == "published" else "str") for c in COLUMNS})


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def query_terms(query: str) -> list[str]:
    """Lower-cased words of a query used to filter RSS items (an item matches if it contains any)."""
    return [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 1 and w not in _STOPWORDS]


def gdelt_query(query: str, lang: str | None = "english") -> str:
    """GDELT rejects OR'd terms that are not parenthesised, and reads an unquoted multi-word term inside
    an OR loosely: wrap a bare top-level OR query and quote its phrases. ``lang`` adds a sourcelang filter
    (GDELT otherwise returns every language)."""
    q = query.strip()
    if " OR " in q and "(" not in q:
        terms = [t.strip() for t in q.split(" OR ") if t.strip()]
        q = "(" + " OR ".join(f'"{t}"' if " " in t and not t.startswith('"') else t for t in terms) + ")"
    return f"{q} sourcelang:{lang}" if lang and "sourcelang:" not in q else q


def parse_rss(content: bytes, source: str) -> list[dict]:
    """Parse an RSS/Atom body into news rows (published is tz-naive UTC). Undated items are dropped."""
    rows = []
    for e in feedparser.parse(content).entries:
        stamp = e.get("published_parsed") or e.get("updated_parsed")
        if stamp is None or not e.get("title"):
            continue
        rows.append({
            "published": dt.datetime(*stamp[:6]), "source": source, "title": _clean(e["title"]),
            "url": e.get("link", ""), "summary": _clean(e.get("summary", ""))[:600],
        })
    return rows


def parse_gdelt(payload: dict) -> list[dict]:
    """Parse a GDELT DOC artlist JSON response (no summaries are provided)."""
    rows = []
    for a in payload.get("articles", []):
        try:
            seen = dt.datetime.strptime(a["seendate"], "%Y%m%dT%H%M%SZ")
        except (KeyError, ValueError):
            continue
        rows.append({
            "published": seen, "source": a.get("domain", "GDELT"), "title": _clean(a.get("title", "")),
            "url": a.get("url", ""), "summary": "",
        })
    return rows


def _collect(query: str, days: int, max_items: int) -> pd.DataFrame:
    rows: list[dict] = []
    ok = 0
    terms = query_terms(query)
    def gdelt() -> list[dict] | None:
        try:
            resp = _http.get(
                GDELT_URL,
                {"query": gdelt_query(query), "mode": "artlist", "format": "json", "sort": "datedesc",
                 "timespan": f"{days}d", "maxrecords": min(max(max_items, 1), 250)},
                timeout=15.0, retries=0,  # GDELT throttles hard (1 req / 5 s); RSS covers the gap
            )
            try:
                payload = resp.json()
            except ValueError as e:  # errors (bad query syntax, throttling) come back as plain text
                raise _http.DataError(f"non-JSON answer: {resp.text.strip()[:120]}") from e
            return parse_gdelt(payload)
        except _http.DataError as e:
            log.warning("GDELT unavailable: %s", e)
            return None

    def feed(source: str, url: str) -> list[dict] | None:
        try:
            items = parse_rss(_http.get(url, timeout=10.0, retries=0).content, source)
        except _http.DataError as e:
            log.warning("feed %s unavailable: %s", source, e)
            return None
        out = []
        for r in items:
            words = set(re.findall(r"[a-z0-9]+", f"{r['title']} {r['summary']}".lower()))
            if not terms or words.intersection(terms):
                out.append(r)
        return out

    with ThreadPoolExecutor(max_workers=len(FEEDS) + 1) as pool:  # sources in parallel
        futures = ([pool.submit(gdelt)] if terms else []) + [pool.submit(feed, s, u) for s, u in FEEDS.items()]
        for f in futures:
            res = f.result()
            if res is not None:
                ok += 1
                rows += res
    if not ok:
        raise _http.DataError("no news source reachable")
    if not rows:
        return _empty()
    return pd.DataFrame(rows, columns=COLUMNS)


def fetch(query: str, days: int = 7, max_items: int = 50) -> pd.DataFrame:
    """Newest-first headlines of the last `days` days matching `query` (columns published [UTC], source,
    title, url, summary). RSS items match on any query word; GDELT applies its own query syntax. Never
    raises on source failures: returns stale cache or an empty frame with a logged warning."""
    digest = hashlib.sha1(f"{query}|{days}|{max_items}".encode()).hexdigest()[:8]
    name = f"news_{'_'.join(query_terms(query))[:40]}_{digest}"
    try:
        df = store.cached(name, lambda: _collect(query, days, max_items), MAX_AGE)
    except _http.DataError as e:
        log.warning("news unavailable: %s", e)
        return _empty()
    if df.empty:
        return df
    cutoff = pd.Timestamp(dt.datetime.now(dt.UTC).replace(tzinfo=None)) - pd.Timedelta(days=days)
    df = df[df["published"] >= cutoff].sort_values("published", ascending=False, kind="stable")
    df = df[~df["title"].str.lower().duplicated()]
    return df.head(max_items).reset_index(drop=True)
