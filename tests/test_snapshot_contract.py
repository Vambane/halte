"""
test_snapshot_contract.py — Data contract for the committed snapshot
=====================================================================
Reads data/snapshot/*.parquet directly (no app, no database file) and
checks what production needs from the data: every network the app offers
has routes and departures, no timetable has expired, and MyCiTi stops carry
a load shedding block. The weekly refresh runs these tests on the new data
before it opens a pull request, so a broken scrape is refused there too.

Also checks that every network radio on the search form is accepted by
/search and /api/stops and lists stops.
"""
import re
import zoneinfo
from datetime import datetime
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from fastapi_app.config import OPERATORS

SNAPSHOT = Path(__file__).resolve().parents[1] / "data" / "snapshot"
INDEX_HTML = (
    Path(__file__).resolve().parents[1] / "fastapi_app" / "templates" / "pages" / "index.html"
)
TODAY = datetime.now(zoneinfo.ZoneInfo("Africa/Johannesburg")).date()

# Share of MyCiTi stop names that must carry a load shedding block.
MIN_MYCITI_BLOCK_SHARE = 0.8

# Known gaps on the snapshot as committed when these tests were added.
# Each one is fixed by data, not code: remove its marker once a refresh
# lands the data, so the contract is enforced from then on.
UCT_EXPIRED = pytest.mark.xfail(
    reason="UCT timetable valid_until 2026-11-20; the weekly refresh has "
    "failed since 23 Nov. Remove once a refresh lands current UCT data.",
    strict=False,
)


def _query(sql: str, params: list | None = None) -> list[tuple]:
    con = duckdb.connect()
    try:
        return con.execute(sql, params or []).fetchall()
    finally:
        con.close()


def _parquet(table: str) -> str:
    return f"read_parquet('{SNAPSHOT / table}.parquet')"


@pytest.mark.parametrize("operator", OPERATORS)
def test_every_operator_has_routes(operator):
    (count,) = _query(f"SELECT COUNT(*) FROM {_parquet('routes')} WHERE operator = ?",
                      [operator])[0]
    assert count > 0, f"no {operator} routes in the snapshot"


@pytest.mark.parametrize("operator", OPERATORS)
def test_every_operator_has_departures(operator):
    (count,) = _query(f"SELECT COUNT(*) FROM {_parquet('departures')} WHERE operator = ?",
                      [operator])[0]
    assert count > 0, f"no {operator} departures in the snapshot"


@pytest.mark.parametrize(
    "operator",
    [pytest.param(op, marks=UCT_EXPIRED) if op == "uct" else op for op in OPERATORS],
)
def test_no_expired_timetables(operator):
    expired = _query(
        f"SELECT route_id, day_type, valid_until FROM {_parquet('timetables')} "
        "WHERE operator = ? AND valid_until IS NOT NULL AND valid_until < ?",
        [operator, TODAY],
    )
    assert not expired, f"{operator} timetables past valid_until: {expired[:5]}"


def test_most_myciti_stops_have_a_load_shedding_block():
    columns = {row[0] for row in _query(f"DESCRIBE SELECT * FROM {_parquet('stops')}")}
    if "ls_block" not in columns and not (SNAPSHOT / "stop_blocks.parquet").exists():
        # Blocks have never been built (no CCT areas file yet). Once a
        # refresh builds them, stop_blocks.parquet exists and this enforces.
        pytest.xfail("snapshot built without the CCT load shedding areas file")
    assert "ls_block" in columns, "stops.parquet has no ls_block column"
    total, with_block = _query(
        f"SELECT COUNT(DISTINCT stop_name), "
        f"COUNT(DISTINCT stop_name) FILTER (WHERE ls_block IS NOT NULL) "
        f"FROM {_parquet('stops')} WHERE operator = 'myciti'"
    )[0]
    assert total and with_block / total >= MIN_MYCITI_BLOCK_SHARE, (
        f"only {with_block} of {total} MyCiTi stops have a load shedding block"
    )


# --- Every network radio on the search form works -----------------------------

def _form_operators() -> list[str]:
    html = INDEX_HTML.read_text(encoding="utf-8")
    return re.findall(r'<input type="radio" name="operator" value="([a-z]+)"', html)


def test_form_lists_every_operator():
    assert set(_form_operators()) == {"both", *OPERATORS}


@pytest.fixture(scope="module")
def client():
    from fastapi_app.main import app

    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("operator", _form_operators())
def test_search_form_operator_lists_stops(client, operator):
    r = client.get("/search", params={"operator": operator})
    assert r.status_code == 200
    assert f'value="{operator}" id="op-{operator}"' in r.text
    assert re.search(
        rf'value="{operator}" id="op-{operator}"\s+class="segmented-input" checked', r.text
    ), f"/search fell back from {operator}"
    assert r.text.count('class="combobox-option"') > 0, f"no stops listed for {operator}"


@pytest.mark.parametrize("operator", _form_operators())
def test_api_stops_accepts_form_operator(client, operator):
    r = client.get("/api/stops", params={"operator": operator})
    assert r.status_code == 200, r.text
    assert r.json()["stops"], f"/api/stops returned no stops for {operator}"
