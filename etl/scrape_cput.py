"""
etl/scrape_cput.py — CPUT Shuttle Static Loader
=================================================
Loads CPUT shuttle timetable data from a transcribed JSON file into the
standard scrape_all() dict format consumed by etl/load_db.py.

Source: Scanned JPG timetable images published by CPUT on Issuu (June 2023).
Data file: data/cput_timetables.json
Disclaimer: Timetable published June 2023 by CPUT. Times may have changed.
            https://www.cput.ac.za/student/campus-life/shuttle-services-transport

Unlike MyCiTi and UCT scrapers, there is no live fetch here — the source
is scanned images, so data is static and loaded from the transcribed JSON.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

DATA_DIR = Path(__file__).parent.parent / "data"
TIMETABLES_JSON = DATA_DIR / "cput_timetables.json"
STOPS_CSV = DATA_DIR / "cput_stops.csv"

DISCLAIMER = (
    "Timetable published June 2023 by CPUT. Times may have changed. "
    "https://www.cput.ac.za/student/campus-life/shuttle-services-transport"
)


def _load_json() -> dict:
    """Load and return the transcribed CPUT timetable JSON."""
    if not TIMETABLES_JSON.exists():
        raise FileNotFoundError(
            f"CPUT timetables JSON not found at {TIMETABLES_JSON}. "
            "Ensure data/cput_timetables.json is committed to the repo."
        )
    with TIMETABLES_JSON.open(encoding="utf-8") as fh:
        return json.load(fh)


def _normalise_time(t: str) -> str:
    """Convert HH:MM to HH:MM:SS for the departures table."""
    parts = t.split(":")
    if len(parts) == 2:
        return f"{parts[0]}:{parts[1]}:00"
    return t


def _build_routes(raw: dict, scraped_at: str) -> list[dict]:
    """Build the routes list from raw JSON data."""
    routes = []
    for route in raw["routes"]:
        routes.append({
            "route_id": route["route_id"],
            "route_name": route["route_name"],
            "route_description": route.get("notes", ""),
            "detail_url": raw.get("disclaimer_url", ""),
            "operator": "cput",
            "scraped_at": scraped_at,
        })
    return routes


def _build_stops(raw: dict, scraped_at: str) -> list[dict]:
    """Build the stops list: one row per unique (stop_name, route_id, direction)."""
    stops = []
    seen: set[tuple] = set()

    for route in raw["routes"]:
        route_id = route["route_id"]
        for dep in route["departures"]:
            key = (route_id, dep["stop_name"], dep["direction"])
            if key in seen:
                continue
            seen.add(key)
            stop_slug = dep["stop_name"].lower().replace(" ", "_")
            stop_id = f"cput_{route_id}_{dep['direction']}_{stop_slug}"
            stops.append({
                "stop_id": stop_id[:64],
                "stop_name": dep["stop_name"],
                "route_id": route_id,
                "stop_sequence": 1,          # CPUT data has no intermediate stops
                "direction": dep["direction"],
                "stop_lat": None,
                "stop_lon": None,
                "operator": "cput",
                "scraped_at": scraped_at,
            })
    return stops


def _build_timetables(raw: dict, scraped_at: str) -> list[dict]:
    """Build the timetables list: one row per (route, day_type)."""
    timetables = []
    seen: set[tuple] = set()

    for route in raw["routes"]:
        route_id = route["route_id"]
        for dep in route["departures"]:
            key = (route_id, dep["day_type"])
            if key in seen:
                continue
            seen.add(key)
            timetables.append({
                "route_id": route_id,
                "route_name": route["route_name"],
                "day_type": dep["day_type"],
                "timetable_url": raw.get("disclaimer_url", ""),
                "valid_from": raw.get("published"),
                "valid_until": None,         # CPUT timetables have no stated expiry
                "operator": "cput",
                "scraped_at": scraped_at,
            })
    return timetables


def _build_departures(raw: dict, scraped_at: str) -> list[dict]:
    """Build individual departure rows from the JSON timetable data."""
    departures = []
    seen: set[tuple] = set()   # deduplicate by (route_id, stop_name, direction, day_type, time)

    for route in raw["routes"]:
        route_id = route["route_id"]
        for dep in route["departures"]:
            stop_name = dep["stop_name"]
            direction = dep["direction"]
            day_type = dep["day_type"]
            for t in dep["times"]:
                departure_time = _normalise_time(t)
                key = (route_id, stop_name, direction, day_type, departure_time)
                if key in seen:
                    continue
                seen.add(key)
                departures.append({
                    "route_id": route_id,
                    "stop_name": stop_name,
                    "direction": direction,
                    "day_type": day_type,
                    "departure_time": departure_time,
                    "trip_id": None,
                    "operator": "cput",
                    "scraped_at": scraped_at,
                })
    return departures


def scrape_all() -> dict[str, list[dict]]:
    """
    Load CPUT shuttle data from the transcribed JSON file.

    Returns the standard ETL dict with keys:
      routes, stops, timetables, departures, inconsistencies

    No network access is performed — data is sourced from the static
    data/cput_timetables.json file transcribed from scanned PDFs.
    """
    log.info("Loading CPUT shuttle data from %s", TIMETABLES_JSON)
    raw = _load_json()
    scraped_at = datetime.now(timezone.utc).isoformat()

    routes = _build_routes(raw, scraped_at)
    stops = _build_stops(raw, scraped_at)
    timetables = _build_timetables(raw, scraped_at)
    departures = _build_departures(raw, scraped_at)

    log.info(
        "CPUT: %d routes, %d stops, %d timetables, %d departures loaded from JSON.",
        len(routes), len(stops), len(timetables), len(departures),
    )

    return {
        "routes": routes,
        "stops": stops,
        "timetables": timetables,
        "departures": departures,
        "inconsistencies": [],   # flagged issues are in TRANSCRIPTION_NOTES.md
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
    data = scrape_all()
    print(f"Routes:     {len(data['routes'])}")
    print(f"Stops:      {len(data['stops'])}")
    print(f"Timetables: {len(data['timetables'])}")
    print(f"Departures: {len(data['departures'])}")
