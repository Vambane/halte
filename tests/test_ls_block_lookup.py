"""stop_ls_block(): per-stop load shedding block lookup used by search and stop pages."""
import logging

import duckdb
import pytest

from fastapi_app.services import ls_service
from fastapi_app.services.ls_service import stop_ls_block


@pytest.fixture(autouse=True)
def _reset_warning_flag():
    ls_service._ls_block_missing_logged.clear()
    yield
    ls_service._ls_block_missing_logged.clear()


def test_returns_block_when_column_present():
    con = duckdb.connect()
    con.execute("CREATE TABLE stops (stop_name VARCHAR, ls_block INTEGER)")
    con.execute("INSERT INTO stops VALUES ('Civic Centre', NULL), ('Civic Centre', 7)")
    assert stop_ls_block(con, "Civic Centre") == 7
    assert stop_ls_block(con, "Nowhere") is None
    assert stop_ls_block(con, None) is None


def test_missing_column_warns_once(caplog):
    con = duckdb.connect()
    con.execute("CREATE TABLE stops (stop_name VARCHAR)")
    with caplog.at_level(logging.DEBUG, logger=ls_service.logger.name):
        for _ in range(3):
            assert stop_ls_block(con, "Civic Centre") is None
    warnings = [r for r in caplog.records if "ls_block" in r.getMessage()]
    assert len(warnings) == 1
    assert warnings[0].levelno == logging.WARNING
