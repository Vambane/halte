"""The region a request is about, and the template context for the switcher.

Order of precedence (first that applies):

1. ``gauteng_enabled`` off: always Cape Town, whatever the request says.
2. An explicit ``?region=`` that names a known region.
3. A specific ``?operator=`` implies its own region (old and shared links).
4. The ``halte_region`` cookie, the visitor's last choice.
5. Cape Town.

Templates get ``region``, the switcher options (only when Gauteng is on) and
the network options for that region.
"""
from __future__ import annotations

from typing import Optional

from fastapi import Request
from starlette.responses import Response

from fastapi_app.config import settings
from regions import (
    DEFAULT_REGION, REGION_LABELS, REGIONS, network_options, region_for,
    resolve_operators,
)

REGION_COOKIE = "halte_region"
REGION_COOKIE_MAX_AGE = 60 * 60 * 24 * 365  # one year


def request_region(request: Request, region: Optional[str] = None,
                   operator: Optional[str] = None) -> str:
    """The region slug for this request (see module docstring)."""
    if not settings.gauteng_enabled:
        return DEFAULT_REGION
    if region in REGIONS:
        return region  # type: ignore[return-value]
    implied = region_for(operator)
    if implied:
        return implied
    cookie = request.cookies.get(REGION_COOKIE)
    if cookie in REGIONS:
        return cookie  # type: ignore[return-value]
    return DEFAULT_REGION


def scoped_operators(operator: Optional[str], region: str) -> tuple[str, ...]:
    """The operators a query may read for this network value and region."""
    return resolve_operators(operator or "both", region)


def network_value(operator: Optional[str], region: str) -> str:
    """The network filter value to show: the operator if it is in *region*, else "both"."""
    return operator if operator in REGIONS[region] else "both"


def region_context(region: str, operator: Optional[str] = None) -> dict:
    """Template context for the region switcher and the network filter."""
    return {
        "region": region,
        "region_label": REGION_LABELS[region],
        "region_query": "" if region == DEFAULT_REGION else f"&region={region}",
        "region_options": (
            [(slug, REGION_LABELS[slug]) for slug in REGIONS]
            if settings.gauteng_enabled else []
        ),
        "network_options": network_options(region),
        "operator": network_value(operator, region),
    }


def remember_region(response: Response, request: Request,
                    region_param: Optional[str], region: str) -> Response:
    """Store an explicit, valid ``?region=`` choice in the cookie."""
    if (settings.gauteng_enabled and region_param in REGIONS
            and request.cookies.get(REGION_COOKIE) != region):
        response.set_cookie(
            REGION_COOKIE, region, max_age=REGION_COOKIE_MAX_AGE,
            httponly=True, samesite="lax", secure=request.url.scheme == "https",
        )
    return response
