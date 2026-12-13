"""Journey times paired by trip_id: skip-stop trips and loop routes."""
import duckdb
import pytest

from etl.scrape_myciti import _parse_timetable_table
from journey import _leg_pairs, _load_lines, _pair_by_trip, find_connections


def _db(rows: list[tuple]) -> duckdb.DuckDBPyConnection:
    """rows: (route_id, stop_name, departure_time, trip_id)."""
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE departures (route_id VARCHAR, direction VARCHAR, stop_name VARCHAR, "
        "day_type VARCHAR, departure_time VARCHAR, trip_id VARCHAR, operator VARCHAR)"
    )
    con.executemany(
        "INSERT INTO departures VALUES (?, 'outbound', ?, 'weekday', ?, ?, 'myciti')", rows
    )
    con.execute("CREATE TABLE routes (route_id VARCHAR, route_name VARCHAR, operator VARCHAR)")
    for route_id in {r[0] for r in rows}:
        con.execute("INSERT INTO routes VALUES (?, ?, 'myciti')", [route_id, route_id])
    return con


def _times(df) -> list[tuple[str, str]]:
    return list(zip(df["dep"], df["arr"]))


# Trip 2 skips B; trip 3 starts at B. A and B both have two departures, so
# position alone would pair A 08:30 (trip 2) with B 09:00 (trip 3).
SKIP_STOP = [
    ("R1", "A", "08:00:00", "t1"), ("R1", "B", "08:10:00", "t1"),
    ("R1", "A", "08:30:00", "t2"), ("R1", "C", "08:45:00", "t2"),
    ("R1", "B", "09:00:00", "t3"), ("R1", "C", "09:15:00", "t3"),
]

# A loop: Hub -> X -> Y -> Hub, twice. Hub is both first and last stop.
LOOP = [
    ("L1", stop, time, trip)
    for trip, hour in (("t1", "08"), ("t2", "09"))
    for stop, time in (("Hub", f"{hour}:00:00"), ("X", f"{hour}:10:00"),
                       ("Y", f"{hour}:20:00"), ("Hub", f"{hour}:30:00"))
]


def test_skip_stop_trip_is_not_paired_with_another_trip():
    con = _db(SKIP_STOP)
    assert _times(find_connections(con, "A", "B", "weekday")) == [("08:00:00", "08:10:00")]
    assert _times(find_connections(con, "A", "C", "weekday")) == [("08:30:00", "08:45:00")]


def test_skip_stop_positional_fallback_still_used_without_trip_ids():
    con = _db([(r, s, t, None) for r, s, t, _ in SKIP_STOP])
    # Without trip_id the old positional pairing applies (and misreads trip 2).
    assert ("08:30:00", "09:00:00") in _times(find_connections(con, "A", "B", "weekday"))


def test_loop_route_into_the_terminus():
    con = _db(LOOP)
    assert _times(find_connections(con, "Y", "Hub", "weekday")) == [
        ("08:20:00", "08:30:00"), ("09:20:00", "09:30:00"),
    ]


def test_loop_route_out_of_the_terminus():
    con = _db(LOOP)
    # Not 08:30 -> 09:10: the 08:30 is trip 1 arriving back at the hub.
    assert _times(find_connections(con, "Hub", "X", "weekday")) == [
        ("08:00:00", "08:10:00"), ("09:00:00", "09:10:00"),
    ]


def test_loop_boards_at_the_later_pass():
    pairs = _pair_by_trip(
        ["08:00:00", "08:30:00"], ["t1", "t1"], ["08:40:00"], ["t1"],
    )
    assert pairs == [("08:30:00", "08:40:00")]


def test_transfer_legs_pair_by_trip():
    lines = _load_lines(_db(SKIP_STOP + LOOP), "weekday")
    assert [p[:2] for p in _leg_pairs(lines[("R1", "outbound")], "A", "B")] == [
        ("08:00:00", "08:10:00"),
    ]
    assert [p[:2] for p in _leg_pairs(lines[("L1", "outbound")], "Y", "Hub")] == [
        ("08:20:00", "08:30:00"), ("09:20:00", "09:30:00"),
    ]


@pytest.mark.parametrize("trip_prefix", [None, "101-weekday-outbound-p1t1"])
def test_myciti_parser_emits_one_trip_id_per_column(trip_prefix):
    table = [
        ["Civic Centre", "Dep", "05:50", "06:50", "07:50"],
        ["Adderley", "", "05:53", "-", "07:53"],
        ["Wexford", "Arr", "06:12", "07:12", "08:12"],
    ]
    _, deps = _parse_timetable_table(
        table, "101", "weekday", "outbound", "now", trip_prefix=trip_prefix
    )
    by_trip: dict[str, list[str]] = {}
    for d in deps:
        by_trip.setdefault(d["trip_id"], []).append(d["stop_name"])
    assert sorted(by_trip.values(), key=len) == [
        ["Civic Centre", "Wexford"],
        ["Civic Centre", "Adderley", "Wexford"],
        ["Civic Centre", "Adderley", "Wexford"],
    ]
    prefix = trip_prefix or "101-weekday-outbound"
    assert all(t.startswith(prefix + "-c") for t in by_trip)
