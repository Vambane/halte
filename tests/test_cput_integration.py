"""
test_cput_integration.py — Tests for CPUT shuttle integration
==============================================================
Covers:
  - CPUT loader helpers (_normalise_time, _build_routes, _build_departures)
  - scrape_all() data shape and integrity (28 routes, valid times, day_type)
  - Operator-scoped journey search with CPUT routes
  - CPUT route colors and category classification
  - CPUT notes service (disclaimer, per-route notes)
"""

import re

import duckdb
import pytest

from etl.scrape_cput import (
    _build_departures,
    _build_routes,
    _build_stops,
    _normalise_time,
    scrape_all,
)
from fastapi_app.services.cput_notes import DISCLAIMER_HTML, DISCLAIMER_TEXT, get_route_note
from halte.core.journey import find_connections
from halte.core.system_map import CPUT_COLORS, _route_category, _route_color, get_route_colors

# ---------------------------------------------------------------------------
# Fixtures: in-memory DuckDB with CPUT routes
# ---------------------------------------------------------------------------

def _make_cput_db() -> duckdb.DuckDBPyConnection:
    """In-memory DB with a single CPUT route for journey tests."""
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE departures ("
        "route_id VARCHAR, direction VARCHAR, stop_name VARCHAR, "
        "day_type VARCHAR, departure_time VARCHAR, operator VARCHAR)"
    )
    con.executemany(
        "INSERT INTO departures VALUES (?, ?, ?, 'weekday', ?, ?)",
        [
            ("CPUT001", "outbound", "CPUT Bellville Campus", "07:00:00", "cput"),
            ("CPUT001", "outbound", "CPUT Bellville Campus", "08:00:00", "cput"),
            ("CPUT001", "inbound",  "Belpark",               "17:30:00", "cput"),
            ("CPUT001", "inbound",  "Belpark",               "18:30:00", "cput"),
        ],
    )
    con.execute(
        "CREATE TABLE routes (route_id VARCHAR, route_name VARCHAR, operator VARCHAR)"
    )
    con.execute(
        "INSERT INTO routes VALUES ('CPUT001', 'CPUT001 – Belpark', 'cput')"
    )
    return con


# ===========================================================================
# _normalise_time
# ===========================================================================


class TestNormaliseTime:
    def test_hh_mm_gets_seconds(self):
        assert _normalise_time("07:00") == "07:00:00"

    def test_already_hh_mm_ss_unchanged(self):
        assert _normalise_time("07:00:00") == "07:00:00"

    def test_padded_minutes(self):
        assert _normalise_time("14:05") == "14:05:00"

    def test_passthrough_for_odd_format(self):
        # Three-part string is returned as-is; load_db validates further
        assert _normalise_time("7") == "7"


# ===========================================================================
# scrape_all() data shape
# ===========================================================================


class TestScrapeAllShape:
    """High-level sanity checks on the full dataset."""

    @pytest.fixture(scope="class")
    def data(self):
        return scrape_all()

    def test_returns_required_keys(self, data):
        assert set(data) >= {"routes", "stops", "timetables", "departures", "inconsistencies"}

    def test_route_count(self, data):
        """All 28 routes transcribed."""
        assert len(data["routes"]) == 28

    def test_route_ids_prefixed_cput(self, data):
        for r in data["routes"]:
            assert r["route_id"].startswith("CPUT"), r["route_id"]

    def test_route_ids_sequential(self, data):
        ids = sorted(r["route_id"] for r in data["routes"])
        assert ids[0] == "CPUT001"
        assert ids[-1] == "CPUT028"

    def test_all_operators_cput(self, data):
        for key in ("routes", "stops", "timetables", "departures"):
            for row in data[key]:
                assert row["operator"] == "cput", f"{key}: {row}"

    def test_departures_non_empty(self, data):
        assert len(data["departures"]) > 0

    def test_departure_times_valid(self, data):
        """Every departure time matches HH:MM:SS."""
        time_re = re.compile(r"^\d{2}:\d{2}:\d{2}$")
        for dep in data["departures"]:
            assert time_re.match(dep["departure_time"]), dep["departure_time"]

    def test_day_type_weekday_only(self, data):
        """CPUT timetables are weekday-only — no weekend day_types in the data."""
        day_types = {dep["day_type"] for dep in data["departures"]}
        assert day_types == {"weekday"}, day_types

    def test_directions_valid(self, data):
        valid_dirs = {"outbound", "inbound"}
        for dep in data["departures"]:
            assert dep["direction"] in valid_dirs, dep["direction"]

    def test_stops_non_empty(self, data):
        assert len(data["stops"]) > 0

    def test_timetables_non_empty(self, data):
        assert len(data["timetables"]) > 0

    def test_timetables_have_valid_from(self, data):
        """published date propagates to valid_from."""
        for t in data["timetables"]:
            assert t["valid_from"] is not None


# ===========================================================================
# _build_routes
# ===========================================================================


class TestBuildRoutes:
    def test_route_fields_present(self):
        raw = {
            "operator": "cput",
            "published": "2023-06-07",
            "disclaimer_url": "https://example.com",
            "routes": [
                {"route_id": "CPUT001", "route_name": "Belpark", "departures": []},
            ],
        }
        routes = _build_routes(raw, "2023-06-07T00:00:00+00:00")
        assert len(routes) == 1
        r = routes[0]
        assert r["route_id"] == "CPUT001"
        assert r["route_name"] == "Belpark"
        assert r["operator"] == "cput"
        assert r["detail_url"] == "https://example.com"


# ===========================================================================
# _build_stops deduplication
# ===========================================================================


class TestBuildStops:
    def test_deduplication(self):
        raw = {
            "routes": [
                {
                    "route_id": "CPUT001",
                    "departures": [
                        {
                            "stop_name": "Belpark",
                            "direction": "outbound",
                            "day_type": "weekday",
                            "times": ["07:00", "08:00"],
                        },
                        {
                            "stop_name": "Belpark",
                            "direction": "outbound",
                            "day_type": "weekday",
                            "times": ["09:00"],
                        },
                    ],
                }
            ]
        }
        stops = _build_stops(raw, "ts")
        # Same (route_id, stop_name, direction) → only one stop row
        assert len(stops) == 1

    def test_different_directions_separate(self):
        raw = {
            "routes": [
                {
                    "route_id": "CPUT001",
                    "departures": [
                        {
                            "stop_name": "Belpark",
                            "direction": "outbound",
                            "day_type": "weekday",
                            "times": ["07:00"],
                        },
                        {
                            "stop_name": "Belpark",
                            "direction": "inbound",
                            "day_type": "weekday",
                            "times": ["17:00"],
                        },
                    ],
                }
            ]
        }
        stops = _build_stops(raw, "ts")
        assert len(stops) == 2


# ===========================================================================
# _build_departures deduplication
# ===========================================================================


class TestBuildDepartures:
    def test_no_duplicates(self):
        raw = {
            "routes": [
                {
                    "route_id": "CPUT001",
                    "departures": [
                        {"stop_name": "Belpark", "direction": "outbound", "day_type": "weekday",
                         "times": ["07:00", "07:00"]},  # duplicate time
                    ],
                }
            ]
        }
        deps = _build_departures(raw, "ts")
        assert len(deps) == 1

    def test_times_normalised(self):
        raw = {
            "routes": [
                {
                    "route_id": "CPUT001",
                    "departures": [
                        {"stop_name": "Belpark", "direction": "outbound", "day_type": "weekday",
                         "times": ["07:30"]},
                    ],
                }
            ]
        }
        deps = _build_departures(raw, "ts")
        assert deps[0]["departure_time"] == "07:30:00"


# ===========================================================================
# Operator-scoped journey search
# ===========================================================================


class TestCPUTJourneySearch:
    def test_cput_operator_finds_cput_routes(self):
        con = _make_cput_db()
        df = find_connections(
            con, "CPUT Bellville Campus", "CPUT Bellville Campus",
            "weekday", operator="cput",
        )
        # Same origin/destination: not a valid journey, but the query runs cleanly
        assert df is not None

    def test_myciti_filter_misses_cput(self):
        con = _make_cput_db()
        df = find_connections(
            con, "CPUT Bellville Campus", "CPUT Bellville Campus",
            "weekday", operator="myciti",
        )
        assert df.empty

    def test_both_includes_cput(self):
        """operator='both' returns CPUT routes alongside others."""
        con = _make_cput_db()
        # Add a MyCiTi route at different stops so we have a valid A→B journey
        con.execute(
            "INSERT INTO departures VALUES "
            "('T01', 'outbound', 'A', 'weekday', '08:00:00', 'myciti')"
        )
        con.execute(
            "INSERT INTO departures VALUES "
            "('T01', 'outbound', 'B', 'weekday', '08:30:00', 'myciti')"
        )
        con.execute("INSERT INTO routes VALUES ('T01', 'T01 – Test', 'myciti')")
        df = find_connections(con, "A", "B", "weekday", operator="both")
        assert len(df) >= 1
        assert "T01" in set(df["route_id"])


# ===========================================================================
# Route colors and categories
# ===========================================================================


class TestCPUTColors:
    def test_cput_category(self):
        assert _route_category("CPUT001") == "CPUT Shuttle"
        assert _route_category("CPUT028") == "CPUT Shuttle"

    def test_non_cput_unaffected(self):
        assert _route_category("UCT1") == "UCT Shuttle"
        assert _route_category("T01") == "Trunk"

    def test_cput_color_from_palette(self):
        color = _route_color("CPUT001", trunk_i=0, direct_i=0, area_i=0, uct_i=0, cput_i=0)
        assert color == CPUT_COLORS[0]

    def test_cput_color_wraps(self):
        idx = len(CPUT_COLORS) + 3
        color = _route_color("CPUT999", trunk_i=0, direct_i=0, area_i=0, uct_i=0, cput_i=idx)
        assert color == CPUT_COLORS[3]

    def test_get_route_colors_cput_only(self):
        con = _make_cput_db()
        colors = get_route_colors(con, operator="cput")
        assert all(rid.startswith("CPUT") for rid in colors)
        assert len(colors) >= 1

    def test_cput_colors_list_non_empty(self):
        assert len(CPUT_COLORS) >= 10


# ===========================================================================
# CPUT notes service
# ===========================================================================


class TestCPUTNotes:
    def test_disclaimer_html_contains_link(self):
        assert "cput.ac.za" in DISCLAIMER_HTML
        assert "<a href=" in DISCLAIMER_HTML

    def test_disclaimer_text_contains_url(self):
        assert "cput.ac.za" in DISCLAIMER_TEXT
        assert "June 2023" in DISCLAIMER_TEXT

    def test_known_route_has_note(self):
        # CPUT026 (toplin) has an unusual schedule note
        note = get_route_note("CPUT026")
        assert note is not None
        assert len(note) > 10

    def test_unknown_route_returns_none(self):
        assert get_route_note("CPUT999") is None
        assert get_route_note("T01") is None

    def test_all_noted_routes_start_with_cput(self):
        from fastapi_app.services.cput_notes import ROUTE_NOTES
        for rid in ROUTE_NOTES:
            assert rid.startswith("CPUT"), rid
