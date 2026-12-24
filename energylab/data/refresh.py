"""Warm the local cache from every source, reporting what worked."""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from energylab.contracts import PRODUCTS
from energylab.data import cftc, eia, fred, news, options, yahoo

log = logging.getLogger(__name__)

FRED_SERIES = ("DCOILWTICO", "DCOILBRENTEU", "DHHNGSP", "DDFUELNYH", "DEXUSEU")
FX_TICKER = "EURUSD=X"
ETFS = ("USO", "UNG")
NEWS_QUERY = "oil OR gas OR OPEC"


def refresh_all(symbols: list[str] | None = None, *, include_news: bool = True) -> dict[str, dict[str, Any]]:
    """Fetch (through the cache, so fresh entries are not re-downloaded) histories, curves, FX, FRED, EIA,
    CFTC, ETF chains and news. Returns {task: {"ok": bool, "rows": int, "error": str | None}}; one failing
    source never stops the others. A stale-cache fallback counts as ok and is logged by the store."""
    syms = [s.upper() for s in symbols] if symbols else list(PRODUCTS)
    tasks: dict[str, Callable[[], Any]] = {}
    for s in syms:
        tasks[f"history:{s}"] = lambda s=s: yahoo.history(s)
        tasks[f"curve:{s}"] = lambda s=s: yahoo.curve(s)
        if s in cftc.CODES:
            tasks[f"cot:{s}"] = lambda s=s: cftc.cot(s)
    tasks[f"history:{FX_TICKER}"] = lambda: yahoo.history(FX_TICKER)
    for sid in FRED_SERIES:
        tasks[f"fred:{sid}"] = lambda sid=sid: fred.series(sid)
    for alias in eia.SERIES:
        tasks[f"eia:{alias}"] = lambda alias=alias: eia.weekly(alias)
    for etf in ETFS:
        tasks[f"options:{etf}"] = lambda etf=etf: options.etf_option_chain(etf)
    if include_news:
        tasks["news"] = lambda: news.fetch(NEWS_QUERY)

    report: dict[str, dict[str, Any]] = {}
    for name, task in tasks.items():
        try:
            rows = len(task())
            report[name] = {"ok": rows > 0, "rows": rows, "error": None if rows else "no data"}
        except Exception as e:  # report and carry on
            log.warning("refresh %s failed: %s", name, e)
            report[name] = {"ok": False, "rows": 0, "error": str(e)}
    return report
