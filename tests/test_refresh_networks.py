"""tools/refresh_networks.py: each network is scraped and checked on its own."""
import subprocess
from pathlib import Path

import duckdb
import pytest

from tools import refresh_networks


def _write_snapshot(snap: Path, routes: dict[str, int]) -> None:
    """routes/departures parquet with *routes[operator]* routes, 10 departures each."""
    snap.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    rows = [(op, f"{op}-{i}") for op, n in routes.items() for i in range(n)]
    con.execute("CREATE TABLE routes (operator VARCHAR, route_id VARCHAR)")
    con.executemany("INSERT INTO routes VALUES (?, ?)", rows)
    con.execute("CREATE TABLE departures AS SELECT r.* FROM routes r, range(10)")
    for table in ("routes", "departures"):
        con.execute(f"COPY {table} TO '{snap / table}.parquet' (FORMAT PARQUET)")
    con.close()


@pytest.fixture(name="setup")
def _setup(tmp_path, monkeypatch):
    before = tmp_path / "before"
    _write_snapshot(before, {"myciti": 40, "uct": 15})
    live = tmp_path / "data" / "snapshot"
    _write_snapshot(live, {"myciti": 40, "uct": 15})
    db = tmp_path / "data" / "myciti.duckdb"
    db.write_bytes(b"db-before")
    monkeypatch.setattr(refresh_networks, "SNAPSHOT", live)
    return {"before": before, "live": live, "db": db, "work": tmp_path / "work"}


def _fake_etl(new_routes: dict[str, int], fail: set[str] = frozenset()):
    def etl(operator, db_path):
        if operator in fail:
            return subprocess.CompletedProcess([], 1, "", "scrape failed\n")
        _write_snapshot(db_path.parent / "snapshot", new_routes)
        db_path.write_bytes(f"db-{operator}".encode())
        return subprocess.CompletedProcess([], 0, "", "")
    return etl


def test_passing_network_is_kept(setup):
    etl = _fake_etl({"myciti": 42, "uct": 15})
    out = refresh_networks.refresh_one(
        "myciti", setup["db"], setup["before"], setup["work"], set(), etl=etl
    )
    assert out.accepted
    assert setup["db"].read_bytes() == b"db-myciti"
    assert refresh_networks.counts(setup["live"])[("myciti", "routes")] == 42


def test_short_network_is_refused_and_data_kept(setup):
    etl = _fake_etl({"myciti": 20, "uct": 15})
    out = refresh_networks.refresh_one(
        "myciti", setup["db"], setup["before"], setup["work"], set(), etl=etl
    )
    assert not out.accepted
    assert "myciti routes: 40 -> 20" in out.reason
    assert setup["db"].read_bytes() == b"db-before"
    assert refresh_networks.counts(setup["live"])[("myciti", "routes")] == 40


def test_allow_loss_accepts_a_smaller_timetable(setup):
    etl = _fake_etl({"myciti": 40, "uct": 5})
    out = refresh_networks.refresh_one(
        "uct", setup["db"], setup["before"], setup["work"], {"uct"}, etl=etl
    )
    assert out.accepted and "allowed to shrink" in out.reason


def test_failed_scrape_is_refused(setup):
    out = refresh_networks.refresh_one(
        "uct", setup["db"], setup["before"], setup["work"], set(),
        etl=_fake_etl({}, fail={"uct"}),
    )
    assert not out.accepted and "exit 1" in out.reason
    assert setup["db"].read_bytes() == b"db-before"


def test_report_lists_kept_and_refused():
    text = refresh_networks.report([
        refresh_networks.Outcome("myciti", True, "passed", ["myciti routes 40 -> 42"]),
        refresh_networks.Outcome("uct", False, "lost more than 10%: uct routes: 15 -> 5"),
    ])
    assert text.startswith("Updated: myciti\n")
    assert "- uct: lost more than 10%: uct routes: 15 -> 5" in text
    assert "myciti routes 40 -> 42" in text


@pytest.mark.parametrize("operator", refresh_networks.OPERATORS)
def test_run_etl_accepts_every_operator_flag(operator, tmp_path):
    """The flag refresh_networks passes must parse; --inspect on a missing DB exits 1, not 2."""
    missing = tmp_path / "missing.duckdb"
    result = subprocess.run(
        [refresh_networks.sys.executable, str(refresh_networks.REPO / "run_etl.py"),
         f"--{operator}", "--inspect", "--db", str(missing)],
        check=False, capture_output=True, text=True,
    )
    assert "unrecognized arguments" not in result.stderr
    assert result.returncode == 1
