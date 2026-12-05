"""JSON API endpoints for AJAX requests."""
import logging
from typing import Any, Dict, Optional

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from fastapi_app.config import OPERATOR_FILTERS
from fastapi_app.dependencies import get_connection
from fastapi_app.services.region import request_region, scoped_operators
from fastapi_app.services.stop_locations import stop_locations
from fastapi_app.services.trip_preview import build_trip_preview
from regions import REGIONS, operator_clause
from system_map import build_network

logger = logging.getLogger(__name__)

OPERATOR_PATTERN = "^(" + "|".join(OPERATOR_FILTERS) + ")$"
REGION_PATTERN = "^(" + "|".join(REGIONS) + ")$"

router = APIRouter()


@router.get("/map/network")
def network_data(
    request: Request,
    operator: Optional[str] = Query("both", pattern=OPERATOR_PATTERN),
    region: Optional[str] = Query(None, pattern=REGION_PATTERN),
    conn: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> Dict[str, Any]:
    """
    Get network graph data for the system map.

    Args:
        operator: 'both' or one operator (regions.py) — filter to one network.
        region: 'cape-town' or 'gauteng'; defaults as services/region.py says.

    Returns:
        Dict containing nodes, links, routes, and paths for Leaflet rendering
    """
    try:
        logger.info(f"Building network graph (operator={operator})...")
        reg = request_region(request, region, operator)
        network = build_network(conn, operator=scoped_operators(operator, reg))
        logger.info(
            f"Network graph built: {len(network.get('nodes', []))} nodes, "
            f"{len(network.get('routes', []))} routes"
        )
        return network
    except Exception as e:
        logger.error(f"Error building network data: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail="Failed to build network data"
        ) from e


@router.get("/stops")
def list_stops(
    request: Request,
    operator: Optional[str] = Query("both", pattern=OPERATOR_PATTERN),
    region: Optional[str] = Query(None, pattern=REGION_PATTERN),
    conn: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> Dict[str, Any]:
    """
    Get list of all stops for autocomplete/dropdown.

    Args:
        operator: 'both' or one operator (regions.py) — filter to one network.
        region: 'cape-town' or 'gauteng'; defaults as services/region.py says.

    Returns:
        Dict with stops list
    """
    try:
        reg = request_region(request, region, operator)
        where, params = operator_clause(scoped_operators(operator, reg), keyword="WHERE")
        result = conn.execute(
            f"SELECT DISTINCT stop_name FROM stops {where} ORDER BY stop_name", params
        ).fetchall()
        stops = [row[0] for row in result]
        return {"stops": stops}
    except Exception as e:
        logger.error(f"Error fetching stops: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch stops") from e


@router.get("/stops/locations")
def stop_locations_api(
    request: Request,
    operator: Optional[str] = Query("both", pattern=OPERATOR_PATTERN),
    region: Optional[str] = Query(None, pattern=REGION_PATTERN),
    conn: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> Dict[str, Any]:
    """Coordinates of searchable stops, for "Use my location".

    The browser picks the nearest stop itself; the rider's position is
    never sent here.
    """
    try:
        reg = request_region(request, region, operator)
        return stop_locations(conn, operator or "both", reg)
    except Exception as e:
        logger.error(f"Error fetching stop locations: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch stop locations") from e


@router.get("/trip-preview")
# Each query parameter is a function argument in FastAPI.
# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def trip_preview(
    route_id: str = Query(..., min_length=1),
    direction: str = Query(..., min_length=1),
    day_type: str = Query(..., pattern="^(weekday|saturday|sunday)$"),
    board: str = Query(..., min_length=1),
    alight: str = Query(..., min_length=1),
    dep: str = Query(..., min_length=4),
    arr: Optional[str] = Query(None),
    conn: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> Dict[str, Any]:
    """Timetable-interpolated ghost position for a deliberate trip preview.

    Never starts from legend/stop click — callers must pass an explicit trip.
    Hide reasons: soft pairing, stale scrape, wrong day, past last bus.
    """
    try:
        return build_trip_preview(
            conn,
            route_id=route_id,
            direction=direction,
            day_type=day_type,
            board=board,
            alight=alight,
            dep=dep,
            arr=arr,
        )
    except Exception as e:
        logger.error("Error building trip preview: %s", e, exc_info=True)
        raise HTTPException(
            status_code=500, detail="Failed to build trip preview"
        ) from e
