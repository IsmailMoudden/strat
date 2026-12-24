"""Shared HTTP layer: one httpx client, timeouts, retries with exponential backoff, offline switch."""
from __future__ import annotations

import logging
import os
import re
import time
from typing import Any

import httpx

log = logging.getLogger(__name__)

USER_AGENT = "energylab-research/0.1"
RETRIES = 3
_client: httpx.Client | None = None


class DataError(RuntimeError):
    """A data source could not provide the requested data."""


class OfflineError(DataError):
    """A network access was attempted (or needed) while ENERGYLAB_OFFLINE=1."""


def is_offline() -> bool:
    """True when the environment variable ENERGYLAB_OFFLINE is set to a truthy value."""
    return os.environ.get("ENERGYLAB_OFFLINE", "").strip().lower() in {"1", "true", "yes"}


def client() -> httpx.Client:
    """Return the shared httpx client (created on first use)."""
    global _client
    if _client is None:
        _client = httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    return _client


def redact(text: str) -> str:
    """Mask API keys that may appear in URLs inside error messages."""
    return re.sub(r"(api_key=)[^&\s'\"]+", r"\1***", text)


def get(
    url: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 30.0,
    retries: int = RETRIES,
    backoff: float = 1.0,
) -> httpx.Response:
    """GET a URL, retrying timeouts, transport errors, 429 and 5xx with exponential backoff. Raises
    OfflineError in offline mode and DataError (with API keys masked) when the request finally fails."""
    if is_offline():
        raise OfflineError(f"offline mode: not fetching {redact(url)}")
    reason = ""
    for attempt in range(retries + 1):
        try:
            resp = client().get(url, params=params, timeout=timeout)
        except httpx.TransportError as e:  # includes timeouts
            reason = f"{type(e).__name__}: {redact(str(e))}"
        else:
            if resp.status_code < 400:
                return resp
            reason = f"HTTP {resp.status_code}"
            if resp.status_code != 429 and resp.status_code < 500:
                break
        if attempt < retries:
            delay = backoff * 2**attempt
            log.info("retrying %s in %.1fs (%s)", redact(url), delay, reason)
            time.sleep(delay)
    raise DataError(f"GET {redact(url)} failed: {reason}")
