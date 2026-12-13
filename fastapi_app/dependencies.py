"""FastAPI dependency for the read-only DuckDB connection."""
import logging
from collections.abc import Iterator
from pathlib import Path

import duckdb
from fastapi import HTTPException

from etl.load_db import MIGRATIONS

from .config import settings

logger = logging.getLogger(__name__)

# One read-only connection for the process. Requests never use it directly:
# each gets its own cursor (see get_connection).
_base: list[duckdb.DuckDBPyConnection] = []

SNAPSHOT_DIR = Path(settings.db_path).parent / "snapshot"


def _ensure_database() -> None:
    """Rebuild the DB from Parquet snapshots if it doesn't exist, then run migrations."""
    db_path = Path(settings.db_path)

    if not db_path.exists():
        snapshots = sorted(SNAPSHOT_DIR.glob("*.parquet"))
        if not snapshots:
            raise FileNotFoundError(
                f"Database not found at {db_path} and no Parquet snapshot in "
                f"{SNAPSHOT_DIR}. Cold start requires data/snapshot/*.parquet "
                f"(rebuilds .duckdb on boot — do not run full PDF ETL on cold start)."
            )
        db_path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("Building database from Parquet snapshots...")
        con = duckdb.connect(str(db_path))
        try:
            for pq in snapshots:
                con.execute(
                    f"CREATE TABLE IF NOT EXISTS {pq.stem} AS "
                    "SELECT * FROM read_parquet(?)",
                    [str(pq)],
                )
        finally:
            con.close()
        logger.info("Database rebuilt from snapshots.")

    # Run idempotent migrations so older databases gain new columns.
    # A writable connection requires exclusive access in DuckDB, so if
    # another process already holds the file open we skip gracefully.
    try:
        con = duckdb.connect(str(db_path))
        try:
            for stmt in MIGRATIONS:
                try:
                    con.execute(stmt)
                except duckdb.CatalogException:
                    pass  # Table doesn't exist yet — safe to skip
            logger.info("Schema migrations applied.")
        finally:
            con.close()
    except duckdb.IOException:
        logger.info("Database locked by another process — skipping migrations.")


def init_connection_pool() -> None:
    """Build the database if needed and open the read-only base connection."""
    try:
        _ensure_database()
        _base.append(duckdb.connect(settings.db_path, read_only=True))
        logger.info("Read-only database connection open")
    except Exception as e:
        logger.error(f"Failed to open the database: {e}")
        raise


def close_connection_pool() -> None:
    """Close the base connection at shutdown."""
    for conn in _base:
        try:
            conn.close()
        except Exception as e:
            logger.warning(f"Error closing connection: {e}")
    _base.clear()
    logger.info("Database connection closed")


def is_pool_ready() -> bool:
    """True when the read-only base connection is open."""
    return bool(_base)


def open_cursor() -> duckdb.DuckDBPyConnection:
    """
    Return a new cursor on the base connection. The caller closes it.

    A DuckDB connection object must not be used by two threads at once, and
    plain ``def`` handlers run in FastAPI's threadpool, so every caller gets
    its own ``cursor()`` (an independent connection to the same database).

    Raises:
        HTTPException: If the base connection is not open
    """
    if not _base:
        logger.error("Database connection not initialized")
        raise HTTPException(status_code=500, detail="Database connection not available")
    return _base[0].cursor()


def get_connection() -> Iterator[duckdb.DuckDBPyConnection]:
    """Per-request cursor, closed once the response is sent."""
    cursor = open_cursor()
    try:
        yield cursor
    finally:
        cursor.close()
