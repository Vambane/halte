"""Short-lived cache of journey search results.

A search for the same stops, day and network gives the same rows until the
next deploy, and the expensive part (pairing every departure) does not
depend on the time of the request: "leave now" and "arrive by" filters run
on the cached rows afterwards. Entries live for settings.cache_ttl seconds,
keyed on the database file and every argument of the search.
"""
import threading

import duckdb
import pandas as pd
from cachetools import TTLCache

from fastapi_app.config import settings
from halte.core.cache import database_path
from halte.core.journey import find_connections, find_transfer_connections

_results: TTLCache = TTLCache(maxsize=512, ttl=settings.cache_ttl)
_lock = threading.Lock()


def _cached(fn, con: duckdb.DuckDBPyConnection, *args, **kwargs) -> pd.DataFrame:
    path = database_path(con)
    if path is None:
        return fn(con, *args, **kwargs)
    key = (fn.__name__, path, args, tuple(sorted(kwargs.items())))
    with _lock:
        hit = _results.get(key)
    if hit is None:
        hit = fn(con, *args, **kwargs)
        with _lock:
            _results[key] = hit
    # Callers filter and add columns; never hand out the shared frame.
    return hit.copy()


def direct_connections(con: duckdb.DuckDBPyConnection, *args, **kwargs) -> pd.DataFrame:
    """find_connections, cached for a few minutes."""
    return _cached(find_connections, con, *args, **kwargs)


def transfer_connections(con: duckdb.DuckDBPyConnection, *args, **kwargs) -> pd.DataFrame:
    """find_transfer_connections, cached for a few minutes."""
    return _cached(find_transfer_connections, con, *args, **kwargs)


def clear() -> None:
    """Forget every cached search (tests)."""
    with _lock:
        _results.clear()
