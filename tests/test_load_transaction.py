"""etl/load_db.load(): a failed load rolls back and still records the error."""
from pathlib import Path

import duckdb
import pytest

from etl.load_db import load


def _data(route_id: str, departure_time: str | None = "08:00:00") -> dict:
    return {
        "routes": [{"route_id": route_id, "route_name": route_id}],
        "stops": [{"stop_id": f"{route_id}-1", "stop_name": "Alpha", "route_id": route_id,
                   "stop_sequence": 1, "direction": "outbound"}],
        "timetables": [{"route_id": route_id, "route_name": route_id, "day_type": "weekday"}],
        "departures": [{"route_id": route_id, "stop_name": "Alpha", "direction": "outbound",
                        "day_type": "weekday", "departure_time": departure_time}],
    }


def _rows(db: Path, sql: str) -> list[tuple]:
    con = duckdb.connect(str(db), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_failed_load_keeps_previous_data_and_logs_error(tmp_path):
    db = tmp_path / "t.duckdb"
    load(_data("R1"), db, operator="myciti")

    # departure_time is NOT NULL: the departures insert fails after the
    # delete and the route, stop and timetable inserts have already run.
    with pytest.raises(duckdb.Error):
        load(_data("R2", departure_time=None), db, operator="myciti")

    assert _rows(db, "SELECT route_id FROM routes") == [("R1",)]
    assert _rows(db, "SELECT COUNT(*) FROM departures") == [(1,)]
    assert _rows(db, "SELECT status FROM scrape_log ORDER BY run_id") == [
        ("success",), ("error",),
    ]
