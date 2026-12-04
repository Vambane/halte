"""Guard against an unpinned transitive dependency taking the site down.

On 4 Dec 2026 a clean Render build installed opentelemetry-api 1.46.0
(FastAPI depends on it with no upper bound) and every request returned
500 from FastAPI's built-in telemetry. requirements.txt now pins it.
"""

from pathlib import Path


def test_opentelemetry_api_is_pinned():
    """opentelemetry-api must stay pinned to an exact version."""
    lines = Path("requirements.txt").read_text(encoding="utf-8").splitlines()
    pins = [line for line in lines if line.startswith("opentelemetry-api")]
    assert pins, "opentelemetry-api is not pinned in requirements.txt"
    assert "==" in pins[0], "opentelemetry-api must use an exact == pin"
