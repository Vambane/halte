"""Rate limit on /search and /api/*, and the per-process data caches."""

import duckdb
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from fastapi_app.rate_limit import RateLimiter, client_address, is_limited_path
from halte.core import cache


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _request(headers: dict[str, str], host: str = "10.0.0.1") -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw, "client": (host, 1234)})


def test_bucket_allows_a_burst_then_refills():
    clock = _Clock()
    limiter = RateLimiter(3, clock=clock)
    assert [limiter.check("a") for _ in range(3)] == [None, None, None]
    assert limiter.check("a") == 20  # one token every 20 s at 3 a minute
    assert limiter.check("b") is None  # other addresses have their own budget
    clock.now += 20
    assert limiter.check("a") is None
    assert limiter.check("a") is not None


def test_zero_turns_the_limit_off():
    limiter = RateLimiter(0)
    assert all(limiter.check("a") is None for _ in range(1000))


def test_idle_addresses_are_forgotten():
    clock = _Clock()
    limiter = RateLimiter(5, clock=clock)
    limiter.check("a")
    clock.now += 601
    limiter.check("b")
    assert set(limiter._buckets) == {"b"}


def test_client_address_uses_the_hop_the_proxy_added():
    assert client_address(_request({})) == "10.0.0.1"
    forged = {"X-Forwarded-For": "1.2.3.4, 198.51.100.7"}
    assert client_address(_request(forged)) == "198.51.100.7"


@pytest.mark.parametrize("path, limited", [
    ("/search", True), ("/api/stops", True), ("/api/map/network", True),
    ("/", False), ("/map", False), ("/stop/Civic%20Centre", False),
    ("/static/css/app.css", False), ("/searching", False), ("/health", False),
])
def test_only_search_and_api_are_limited(path, limited):
    assert is_limited_path(path) is limited


def test_over_the_limit_gets_429_with_retry_after():
    from fastapi_app.main import app

    original = app.state.rate_limiter
    app.state.rate_limiter = RateLimiter(2)
    try:
        with TestClient(app) as client:
            codes = [client.get("/api/stops").status_code for _ in range(3)]
            assert codes == [200, 200, 429]
            res = client.get("/api/stops")
            assert int(res.headers["Retry-After"]) >= 1
            assert "Content-Security-Policy" in res.headers
            assert client.get("/").status_code == 200  # pages are not limited
            other = client.get("/api/stops", headers={"X-Forwarded-For": "203.0.113.9"})
            assert other.status_code == 200
    finally:
        app.state.rate_limiter = original


def test_per_database_cache_keys_on_the_file(tmp_path):
    calls = []

    @cache.per_database
    def count(con, table):
        calls.append(table)
        return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    paths = []
    for name, rows in (("a", 2), ("b", 5)):
        path = tmp_path / f"{name}.duckdb"
        con = duckdb.connect(str(path))
        con.execute(f"CREATE TABLE t AS SELECT * FROM range({rows})")
        con.close()
        paths.append(path)
    with duckdb.connect(str(paths[0]), read_only=True) as con:
        assert count(con, "t") == 2
        assert count(con.cursor(), "t") == 2
    with duckdb.connect(str(paths[1]), read_only=True) as con:
        assert count(con, "t") == 5
    assert calls == ["t", "t"]
    memory = duckdb.connect()
    memory.execute("CREATE TABLE t AS SELECT 1")
    count(memory, "t")
    count(memory, "t")
    assert calls == ["t", "t", "t", "t"]  # in-memory databases are not cached


def test_search_results_are_reused_and_not_shared(monkeypatch, tmp_path):
    import pandas as pd

    from fastapi_app.services import search_cache

    calls = []

    def fake(_con, *args):
        calls.append(args)
        return pd.DataFrame({"dep": ["08:00"]})

    monkeypatch.setattr(search_cache, "find_connections", fake)
    path = tmp_path / "db.duckdb"
    duckdb.connect(str(path)).close()
    with duckdb.connect(str(path), read_only=True) as con:
        first = search_cache.direct_connections(con, "A", "B", "weekday", "both")
        first["dep"] = "changed"
        again = search_cache.direct_connections(con, "A", "B", "weekday", "both")
        search_cache.direct_connections(con, "A", "C", "weekday", "both")
    assert again["dep"].tolist() == ["08:00"]
    assert calls == [("A", "B", "weekday", "both"), ("A", "C", "weekday", "both")]
