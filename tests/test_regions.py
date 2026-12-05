"""Regions: Cape Town and Gauteng share one database but never mix.

Trips are joined by stop name, and both cities have a "Civic Centre", so
these tests load a MyCiTi route and a Rea Vaya route that both serve a stop
of that name and check that no query crosses regions. The Gauteng data here
is synthetic (made-up times for test routes); real Rea Vaya and A Re Yeng
data comes from the operators' published timetables.
"""
from __future__ import annotations

import duckdb
import pytest

from etl.frequency import FrequencyWindow, departures_from_first_stop, expand_frequency
from etl.load_db import load
from journey import find_connections, find_transfer_connections
from regions import (
    ALL_OPERATORS, DEFAULT_REGION, REGIONS, check_route_id, network_options,
    normalise_region, operator_clause, resolve_operators,
)
from system_map import get_route_colors


# ---------------------------------------------------------------------------
# Synthetic two-region data (test fixtures, not real timetables)
# ---------------------------------------------------------------------------

def _route(operator, route_id, name, stops, times, day="weekday"):
    """Loader input for one route: *stops* in order, *times* = first-stop departures."""
    routes = [{"route_id": route_id, "route_name": name, "route_description": "",
               "detail_url": "", "operator": operator, "scraped_at": None}]
    stop_rows = [{"stop_id": f"{route_id}-{i}", "stop_name": s, "route_id": route_id,
                  "stop_sequence": i, "direction": "out", "stop_lat": None,
                  "stop_lon": None, "operator": operator, "scraped_at": None}
                 for i, s in enumerate(stops)]
    timetables = [{"route_id": route_id, "route_name": name, "day_type": day,
                   "timetable_url": "", "valid_from": None, "valid_until": None,
                   "operator": operator, "scraped_at": None}]
    deps = []
    for t in times:
        h, m = map(int, t.split(":"))
        for i, s in enumerate(stops):
            total = h * 60 + m + 12 * i
            deps.append({"route_id": route_id, "stop_name": s, "direction": "out",
                         "day_type": day, "departure_time": f"{total // 60:02d}:{total % 60:02d}:00",
                         "trip_id": None, "operator": operator, "scraped_at": None})
    return {"routes": routes, "stops": stop_rows, "timetables": timetables, "departures": deps}


def _merge(*parts):
    return {k: [row for p in parts for row in p[k]] for k in parts[0]}


CAPE_TOWN = _route("myciti", "T01", "T01 Civic Centre - Table View",
                   ["Civic Centre", "Woodbridge", "Table View"], ["06:00", "07:00"])
REA_VAYA = _merge(
    _route("reavaya", "RV-T1", "T1 Civic Centre - Thokoza Park",
           ["Civic Centre", "Library Gardens", "Thokoza Park"], ["06:30", "07:30"]),
    _route("reavaya", "RV-C1", "C1 Thokoza Park - Dobsonville",
           ["Thokoza Park", "Dobsonville"], ["07:10", "08:10"]),
)


@pytest.fixture(name="db_path")
def _db_path(tmp_path):
    path = tmp_path / "regions.duckdb"
    load(CAPE_TOWN, path, operator="myciti")
    load(REA_VAYA, path, operator="reavaya")
    return path


@pytest.fixture(name="con")
def _con(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    yield con
    con.close()


# ---------------------------------------------------------------------------
# regions.py
# ---------------------------------------------------------------------------

class TestResolve:
    def test_every_network_means_the_region(self):
        assert resolve_operators("both", "cape-town") == ("myciti", "uct", "metrorail")
        assert resolve_operators("both", "gauteng") == ("reavaya", "areyeng")

    def test_default_region_is_cape_town(self):
        assert resolve_operators("both") == REGIONS[DEFAULT_REGION]
        assert normalise_region(None) == "cape-town"
        assert normalise_region("atlantis") == "cape-town"

    def test_operator_implies_its_region(self):
        assert normalise_region(None, "reavaya") == "gauteng"
        assert resolve_operators("areyeng") == ("areyeng",)

    def test_operator_from_another_region_reads_as_the_region(self):
        # A stale ?operator= can never pull another city's rows in.
        assert resolve_operators("myciti", "gauteng") == ("reavaya", "areyeng")
        assert resolve_operators("reavaya", "cape-town") == REGIONS["cape-town"]

    def test_unknown_operator_reads_as_the_region(self):
        assert resolve_operators("golden-arrow", "cape-town") == REGIONS["cape-town"]

    def test_clause_is_always_an_explicit_list(self):
        sql, params = operator_clause("both", "gauteng", column="d.operator")
        assert sql == "AND d.operator IN (?, ?)"
        assert params == ["reavaya", "areyeng"]
        sql, params = operator_clause(("uct",), keyword="WHERE")
        assert sql == "WHERE operator IN (?)" and params == ["uct"]

    def test_network_options_follow_the_region(self):
        assert [v for v, _ in network_options("gauteng")] == ["both", "reavaya", "areyeng"]
        assert network_options("cape-town")[0] == ("both", "All")

    def test_all_operators_cape_town_first(self):
        assert ALL_OPERATORS[:3] == ("myciti", "uct", "metrorail")


class TestRouteIds:
    @pytest.mark.parametrize("operator,route_id", [
        ("reavaya", "T1"), ("areyeng", "L2B"), ("metrorail", "S"),
    ])
    def test_unprefixed_ids_are_refused(self, operator, route_id):
        with pytest.raises(ValueError, match="must start with"):
            check_route_id(operator, route_id)

    def test_prefixed_and_legacy_ids_pass(self):
        check_route_id("reavaya", "RV-T1")
        check_route_id("areyeng", "ARY-L2B")
        check_route_id("myciti", "T01")   # MyCiTi and UCT predate the rule
        check_route_id("uct", "UCT1")

    def test_loader_refuses_before_deleting_anything(self, db_path):
        bad = _route("reavaya", "T9", "T9 Bad", ["A", "B"], ["06:00"])
        with pytest.raises(ValueError, match="RV-"):
            load(bad, db_path, operator="reavaya")
        con = duckdb.connect(str(db_path), read_only=True)
        kept = con.execute(
            "SELECT COUNT(*) FROM routes WHERE operator = 'reavaya'").fetchone()[0]
        con.close()
        assert kept == 2  # the earlier Rea Vaya load survives


# ---------------------------------------------------------------------------
# Journey search never leaves its region
# ---------------------------------------------------------------------------

class TestIsolation:
    def test_same_stop_name_in_both_regions(self, con):
        regions = dict(con.execute(
            "SELECT operator, COUNT(*) FROM stops WHERE stop_name = 'Civic Centre' "
            "GROUP BY operator").fetchall())
        assert set(regions) == {"myciti", "reavaya"}

    def test_cape_town_search_ignores_rea_vaya(self, con):
        df = find_connections(con, "Civic Centre", "Thokoza Park", "weekday")
        assert df.empty
        df = find_connections(con, "Civic Centre", "Table View", "weekday")
        assert set(df["route_id"]) == {"T01"}

    def test_gauteng_search_ignores_myciti(self, con):
        df = find_connections(con, "Civic Centre", "Table View", "weekday", region="gauteng")
        assert df.empty
        df = find_connections(con, "Civic Centre", "Thokoza Park", "weekday", region="gauteng")
        assert set(df["route_id"]) == {"RV-T1"}

    def test_operator_implies_region_without_region_param(self, con):
        df = find_connections(con, "Civic Centre", "Thokoza Park", "weekday", "reavaya")
        assert set(df["route_id"]) == {"RV-T1"}

    def test_transfers_stay_in_gauteng(self, con):
        df = find_transfer_connections(
            con, "Civic Centre", "Dobsonville", "weekday", region="gauteng")
        assert not df.empty
        assert all(set(ids) <= {"RV-T1", "RV-C1"} for ids in df["route_ids"])
        cape = find_transfer_connections(con, "Civic Centre", "Dobsonville", "weekday")
        assert cape.empty

    def test_cape_town_colours_unchanged_by_gauteng(self, con, tmp_path):
        alone = tmp_path / "cape.duckdb"
        load(CAPE_TOWN, alone, operator="myciti")
        con_alone = duckdb.connect(str(alone), read_only=True)
        before = get_route_colors(con_alone)
        con_alone.close()
        after = get_route_colors(con)
        assert after["T01"] == before["T01"]
        assert after["RV-T1"] != after["RV-C1"]  # own palette, own slots


# ---------------------------------------------------------------------------
# Frequency services
# ---------------------------------------------------------------------------

class TestFrequency:
    def test_window_is_inclusive(self):
        times = departures_from_first_stop(FrequencyWindow("06:00", "07:00", 20))
        assert times == ["06:00:00", "06:20:00", "06:40:00", "07:00:00"]

    def test_rows_carry_the_flag_and_running_times(self):
        rows = expand_frequency(
            route_id="RV-T1", direction="out", day_type="weekday",
            windows=[FrequencyWindow("06:00", "06:10", 10)],
            stop_offsets=[("Thokoza Park", 0), ("Library Gardens", 35)],
            operator="reavaya",
        )
        assert len(rows) == 4
        assert all(r["is_frequency"] and r["headway_min"] == 10 for r in rows)
        late = [r for r in rows if r["trip_id"] == "F0610"]
        assert [r["departure_time"] for r in late] == ["06:10:00", "06:45:00"]

    def test_running_times_are_required(self):
        win = [FrequencyWindow("06:00", "07:00", 10)]
        for offsets in ([], [("A", 5), ("B", 9)], [("A", 0), ("B", 0)]):
            with pytest.raises(ValueError):
                expand_frequency(route_id="RV-T1", direction="out",
                                 day_type="weekday", windows=win, stop_offsets=offsets)

    @pytest.mark.parametrize("window", [
        FrequencyWindow("06:00", "07:00", 0),
        FrequencyWindow("08:00", "07:00", 10),
        FrequencyWindow("6am", "07:00", 10),
    ])
    def test_bad_windows_are_refused(self, window):
        with pytest.raises(ValueError):
            departures_from_first_stop(window)

    def test_loader_stores_the_flag(self, tmp_path):
        data = _route("reavaya", "RV-T3", "T3", ["A", "B"], [])
        data["departures"] = expand_frequency(
            route_id="RV-T3", direction="out", day_type="weekday",
            windows=[FrequencyWindow("06:00", "06:30", 15)],
            stop_offsets=[("A", 0), ("B", 20)])
        path = tmp_path / "freq.duckdb"
        load(data, path, operator="reavaya")
        con = duckdb.connect(str(path), read_only=True)
        flags = con.execute(
            "SELECT DISTINCT is_frequency, headway_min FROM departures").fetchall()
        con.close()
        assert flags == [(True, 15)]

    def test_timetabled_rows_default_to_not_frequency(self, con):
        flags = {r[0] for r in con.execute("SELECT is_frequency FROM departures").fetchall()}
        assert flags == {False}


# ---------------------------------------------------------------------------
# Web: region switch, flag, cookie, API
# ---------------------------------------------------------------------------

@pytest.fixture(name="client")
def _client(db_path):
    from fastapi.testclient import TestClient  # pylint: disable=import-outside-toplevel

    from fastapi_app.dependencies import get_connection  # pylint: disable=import-outside-toplevel
    from fastapi_app.main import app  # pylint: disable=import-outside-toplevel

    def _conn():
        con = duckdb.connect(str(db_path), read_only=True)
        try:
            yield con
        finally:
            con.close()

    app.dependency_overrides[get_connection] = _conn
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(get_connection, None)


@pytest.fixture(name="gauteng_on")
def _gauteng_on(monkeypatch):
    from fastapi_app.config import settings  # pylint: disable=import-outside-toplevel
    monkeypatch.setattr(settings, "gauteng_enabled", True)


class TestWebFlagOff:
    def test_no_switch_and_cape_town_networks(self, client):
        html = client.get("/search", params={"region": "gauteng"}).text
        assert 'class="region-switch"' not in html
        assert 'value="myciti"' in html and 'value="reavaya"' not in html

    def test_gauteng_operator_cannot_leak_in(self, client):
        stops = client.get("/api/stops", params={"operator": "reavaya"}).json()["stops"]
        assert "Thokoza Park" not in stops and "Table View" in stops

    def test_no_region_cookie_set(self, client):
        r = client.get("/search", params={"region": "gauteng"})
        assert "halte_region" not in r.headers.get("set-cookie", "")


@pytest.mark.usefixtures("gauteng_on")
class TestWebFlagOn:
    def test_switch_shows_both_regions(self, client):
        html = client.get("/search").text
        assert 'class="region-switch"' in html
        assert 'href="/search?region=gauteng"' in html
        assert 'href="/search?region=cape-town"' in html

    def test_gauteng_search_page(self, client):
        r = client.get("/search", params={"region": "gauteng"})
        html = r.text
        assert 'value="reavaya"' in html and 'value="areyeng"' in html
        assert 'value="myciti"' not in html
        assert 'name="region" value="gauteng"' in html
        assert "Johannesburg and Pretoria" in html and "Cape Town's bus" not in html
        assert "halte_region=gauteng" in r.headers.get("set-cookie", "")

    def test_cookie_remembers_the_region(self, client):
        client.cookies.set("halte_region", "gauteng")
        html = client.get("/search").text
        client.cookies.clear()
        assert 'value="reavaya"' in html

    def test_stops_api_is_region_scoped(self, client):
        gp = client.get("/api/stops", params={"region": "gauteng"}).json()["stops"]
        ct = client.get("/api/stops", params={"region": "cape-town"}).json()["stops"]
        assert "Thokoza Park" in gp and "Table View" not in gp
        assert "Table View" in ct and "Thokoza Park" not in ct
        assert "Civic Centre" in gp and "Civic Centre" in ct

    def test_gauteng_results_and_links_keep_the_region(self, client):
        html = client.get("/search", params={
            "from_stop": "Civic Centre", "to_stop": "Thokoza Park",
            "region": "gauteng", "day_type": "weekday", "when": "depart", "at": "06:00",
        }).text
        assert "T1 Civic Centre - Thokoza Park" in html
        assert "region=gauteng" in html
        assert "T01 Civic Centre - Table View" not in html

    def test_cape_town_search_unchanged(self, client):
        html = client.get("/search", params={
            "from_stop": "Civic Centre", "to_stop": "Table View",
            "day_type": "weekday", "when": "depart", "at": "06:00",
        }).text
        assert "T01 Civic Centre - Table View" in html
        assert "T1 Civic Centre - Thokoza Park" not in html
        # Cape Town links keep their old shape: no region parameter added.
        assert "&amp;region=" not in html and "&region=" not in html

    def test_stop_board_is_region_scoped(self, client):
        html = client.get("/stop/Civic Centre", params={
            "region": "gauteng", "day_type": "weekday"}).text
        assert "RV-T1" in html or "T1 Civic Centre - Thokoza Park" in html
        assert "T01 Civic Centre - Table View" not in html

    def test_unknown_region_falls_back(self, client):
        html = client.get("/search", params={"region": "atlantis"}).text
        assert 'value="myciti"' in html
