"""
conftest.py — Shared pytest configuration
==========================================
The test client sends every request from one address, so the per-IP rate
limit would trip across a module. Each test starts with a fresh budget and
no cached search results; tests of the limit itself install their own.
"""

import sys

import pytest


@pytest.fixture(autouse=True)
def _fresh_rate_limit_and_search_cache():
    """Reset the app's per-process state, only if a test imported the app."""
    main = sys.modules.get("fastapi_app.main")
    if main is not None:
        main.app.state.rate_limiter.reset()
    search_cache = sys.modules.get("fastapi_app.services.search_cache")
    if search_cache is not None:
        search_cache.clear()
    yield
