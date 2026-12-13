"""Per-process caches for data that cannot change while the app runs.

The web app serves a database built once from the committed snapshot, so
anything derived from it (a day's lines, route colours) is the same for
every request until the next deploy. Results are kept per database file:
an in-memory database (tests, scratch work) is never cached, and two files
never share an entry.
"""
import functools
import threading
from typing import Callable, Optional, TypeVar

import duckdb

T = TypeVar("T")


def database_path(con: duckdb.DuckDBPyConnection) -> Optional[str]:
    """Path of the database file behind *con*, or None for an in-memory one."""
    row = con.execute(
        "SELECT path FROM duckdb_databases() WHERE database_name = current_database()"
    ).fetchone()
    return row[0] if row and row[0] else None


def per_database(fn: Callable[..., T]) -> Callable[..., T]:
    """Cache ``fn(con, *args)`` for the life of the process, per database file.

    The first argument must be the DuckDB connection; the rest form the key.
    Callers must treat the result as read-only, since every caller shares it.
    """
    store: dict[tuple, T] = {}
    lock = threading.Lock()

    @functools.wraps(fn)
    def wrapper(con: duckdb.DuckDBPyConnection, *args, **kwargs) -> T:
        path = database_path(con)
        if path is None:
            return fn(con, *args, **kwargs)
        key = (path, args, tuple(sorted(kwargs.items())))
        with lock:
            if key in store:
                return store[key]
        value = fn(con, *args, **kwargs)
        with lock:
            return store.setdefault(key, value)

    wrapper.cache_clear = store.clear  # type: ignore[attr-defined]
    return wrapper
