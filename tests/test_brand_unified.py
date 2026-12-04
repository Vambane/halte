"""One brand across the landing page and the app pages.

The landing (/) and the app (/search, /journey, /stop, /map) share
tokens.css: same system font, palette, hairlines and shadows (the
light, minimal iOS skin). These tests stop the two from drifting
apart again (e.g. a second accent colour or the retired yellow
creeping back into the app stylesheets).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fastapi_app.main import app

CSS = Path("fastapi_app/static/css")
APP_SHEETS = ("tokens.css", "base.css", "components.css")
BRAND_ACCENT = "#0071e3"
RETIRED_ACCENTS = ("#c8ff00", "#ffe17c")  # old lime, old butter yellow


@pytest.fixture(name="client", scope="module")
def fixture_client():
    """One app client for the module (starts the app once)."""
    with TestClient(app) as c:
        yield c


def _hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))


def _luminance(h: str) -> float:
    """WCAG relative luminance of a #RRGGBB colour."""
    def ch(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (ch(c) for c in _hex_to_rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, bg: str) -> float:
    """WCAG 2.x contrast ratio between two #RRGGBB colours."""
    a, b = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


@pytest.mark.parametrize("path", ["/", "/search", "/map", "/stop/Civic Centre"])
def test_every_page_loads_shared_tokens(client, path):
    """Landing and app pages all link the one tokens file."""
    html = client.get(path).text
    assert "/static/css/tokens.css" in html


def test_tokens_hold_system_font_and_accent():
    """The system font stack and the one accent live in tokens.css."""
    tokens = (CSS / "tokens.css").read_text().lower()
    assert "-apple-system" in tokens
    assert BRAND_ACCENT in tokens
    # No web fonts at all: nothing to download, no third-party CDN.
    assert "@font-face" not in tokens
    assert "fonts.googleapis.com" not in tokens
    assert "fontshare.com" not in tokens


def test_no_retired_accents_left_in_app_or_map():
    """The old lime and yellow accents are gone from all styles and the map."""
    sheets = [CSS / name for name in (*APP_SHEETS, "ios.css", "landing.css")]
    sheets.append(Path("fastapi_app/static/map/system_map.html"))
    for sheet in sheets:
        text = sheet.read_text().lower()
        for old in RETIRED_ACCENTS:
            assert old not in text, f"retired accent {old} in {sheet}"
        for token in ("var(--lime", "var(--yellow", "var(--charcoal", "var(--sage"):
            assert token not in text, f"{token} used in {sheet}"


def test_app_header_uses_landing_logo_mark(client):
    """App header carries the landing's bolt mark, not the bus emoji."""
    html = client.get("/search").text
    assert 'class="logo-mark"' in html
    assert "&#x1F68D;" not in html  # old bus emoji logo
    assert 'aria-label="Halte home"' in html


def test_landing_does_not_redefine_brand_values():
    """landing.css aliases the shared tokens instead of copying them."""
    landing = (CSS / "landing.css").read_text().lower()
    assert "@font-face" not in landing
    assert BRAND_ACCENT not in landing


@pytest.mark.parametrize(
    "fg,bg,minimum",
    [
        ("#FFFFFF", "#0071E3", 4.5),  # white on accent (primary button, step numbers)
        ("#0066CC", "#FFFFFF", 4.5),  # accent text / links on white
        ("#0066CC", "#F5F5F7", 4.5),  # accent text on the grey ground
        ("#0066CC", "#E8F1FC", 4.5),  # accent text on the accent tint (active nav, pill)
        ("#1D1D1F", "#F5F5F7", 4.5),  # label on the grey ground (departure strip)
        ("#6E6E73", "#FFFFFF", 4.5),  # tertiary text on white
        ("#6E6E73", "#F5F5F7", 4.5),  # tertiary text on the ground (footer, trust strip)
        ("#7A4A00", "#FFF4DB", 4.5),  # warning badge / alert
        ("#064E30", "#D7F0E2", 4.5),  # stage 0 badge
        ("#8A1010", "#FFD9D6", 4.5),  # critical stage badge / danger alert
    ],
)
def test_brand_pairs_meet_wcag_aa(fg, bg, minimum):
    """Every text/fill pair the brand uses passes WCAG AA."""
    assert contrast(fg, bg) >= minimum, f"{fg} on {bg}: {contrast(fg, bg):.2f}"


def test_contrast_comments_in_tokens_are_honest():
    """Ratios written next to text tokens must match the real maths."""
    tokens = (CSS / "tokens.css").read_text()
    pattern = (
        r"--(text-primary|text-secondary|text-tertiary|ls-ok-fg|ls-crit-fg|warning-fg):"
        r"\s*(#[0-9A-Fa-f]{6});\s*/\*\s*([\d.]+):1"
    )
    for name, hex_, ratio in re.findall(pattern, tokens):
        bg = {"ls-ok-fg": "#D7F0E2", "ls-crit-fg": "#FFD9D6",
              "warning-fg": "#FFF4DB"}.get(name, "#FFFFFF")
        assert abs(contrast(hex_, bg) - float(ratio)) < 0.15, name
