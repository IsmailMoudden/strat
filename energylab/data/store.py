"""Parquet cache under $ENERGYLAB_HOME (default ~/.energylab) with DuckDB views on top."""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import duckdb
import pandas as pd

from energylab.data._http import DataError, OfflineError, is_offline, redact

log = logging.getLogger(__name__)

__all__ = ["DataError", "OfflineError", "cache_dir", "cache_path", "cached", "connect", "home", "is_offline"]


def home() -> Path:
    """Root directory of the lab's local data ($ENERGYLAB_HOME or ~/.energylab)."""
    return Path(os.environ.get("ENERGYLAB_HOME") or Path.home() / ".energylab").expanduser()


def cache_dir() -> Path:
    """Directory holding the cached Parquet files (created if missing)."""
    path = home() / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_path(name: str) -> Path:
    """Parquet file for a cache entry; characters outside [A-Za-z0-9_-] become underscores."""
    return cache_dir() / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name)}.parquet"


def _write(df: pd.DataFrame, path: Path) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    os.close(fd)
    try:
        df.to_parquet(tmp)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _read(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    try:
        return pd.read_parquet(path)
    except Exception as e:  # corrupt or partially written file: treat as a cache miss
        log.warning("ignoring unreadable cache file %s: %s", path, e)
        return None


def cached(name: str, fetch: Callable[[], pd.DataFrame], max_age: dt.timedelta) -> pd.DataFrame:
    """Return the cached frame `name` if younger than `max_age`, else call `fetch` and cache its result.
    If the fetch raises, or in offline mode, a stale cache is returned with a warning; with no cache at all
    the error propagates (OfflineError when offline)."""
    path = cache_path(name)
    old = _read(path)
    age = dt.timedelta(seconds=time.time() - path.stat().st_mtime) if old is not None else None
    if old is not None and age <= max_age:
        return old
    if is_offline():
        if old is None:
            raise OfflineError(f"offline mode and nothing cached for {name!r}")
        log.warning("offline: using stale cache for %s (age %s)", name, age)
        return old
    try:
        df = fetch()
    except Exception as e:
        if old is None:
            raise
        log.warning("fetch of %s failed (%s); using stale cache (age %s)", name, redact(str(e)), age)
        return old
    try:
        _write(df, path)
    except Exception as e:  # caching is best-effort, the data itself is fine
        log.warning("could not cache %s: %s", name, e)
    return df


def connect() -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB connection with one view per cached Parquet file (view name = file stem)."""
    con = duckdb.connect()
    for path in sorted(cache_dir().glob("*.parquet")):
        view = path.stem.replace('"', '""')
        file = str(path).replace("'", "''")
        try:
            con.execute(f"CREATE VIEW \"{view}\" AS SELECT * FROM read_parquet('{file}')")
        except duckdb.Error as e:
            log.warning("skipping view over %s: %s", path, e)
    return con
