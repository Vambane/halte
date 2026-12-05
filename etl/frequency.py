"""Expand a published frequency into departure rows.

Some operators (Gauteng BRT trunk routes in particular) publish service as
"every N minutes between A and B" rather than a per-stop timetable. Halte's
journey search pairs legs from departure rows, so a frequency window is
expanded into rows at its headway. Every expanded row carries
``is_frequency=True`` and ``headway_min`` so the UI shows "Every N min"
instead of presenting the minutes as a printed timetable.

Running times between stops must come from the source (a printed running
time, or a timetable for one trip). This module never guesses them: without
offsets there is no honest way to say when a bus reaches the next stop, and
rows that put every stop at the same minute would produce zero-minute rides.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class FrequencyWindow:
    """One published band of service on one route direction and day type."""

    start: str          # first departure from the first stop, HH:MM
    end: str            # last departure from the first stop, HH:MM (inclusive)
    headway_min: int    # minutes between departures


def _minutes(hhmm: str) -> int:
    """Minutes after midnight for HH:MM or HH:MM:SS (hours may pass 23)."""
    parts = hhmm.strip().split(":")
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise ValueError(f"not a clock time: {hhmm!r}")
    hours, minutes = int(parts[0]), int(parts[1])
    if minutes > 59:
        raise ValueError(f"not a clock time: {hhmm!r}")
    return hours * 60 + minutes


def _clock(total: int) -> str:
    """HH:MM:SS for minutes after midnight (24:xx and later kept, like overnight trips)."""
    return f"{total // 60:02d}:{total % 60:02d}:00"


def departures_from_first_stop(window: FrequencyWindow) -> list[str]:
    """Departure times from the first stop, start to end inclusive, as HH:MM:SS."""
    if window.headway_min <= 0:
        raise ValueError(f"headway must be positive, got {window.headway_min}")
    start, end = _minutes(window.start), _minutes(window.end)
    if end < start:
        raise ValueError(f"window ends before it starts: {window.start}-{window.end}")
    return [_clock(t) for t in range(start, end + 1, window.headway_min)]


def expand_frequency(  # pylint: disable=too-many-arguments
    *,
    route_id: str,
    direction: str,
    day_type: str,
    windows: Iterable[FrequencyWindow],
    stop_offsets: list[tuple[str, int]],
    operator: Optional[str] = None,
) -> list[dict]:
    """Departure rows for every stop, for every trip in *windows*.

    Args:
        stop_offsets: ``(stop_name, minutes after the first stop)`` in route
            order, from the source. The first offset must be 0 and offsets
            must increase.

    Each trip gets a ``trip_id`` (``F`` + first-stop time) so the rows of one
    run stay together.
    """
    if not stop_offsets or stop_offsets[0][1] != 0:
        raise ValueError("stop_offsets must start with the first stop at 0 minutes")
    offsets = [minutes for _, minutes in stop_offsets]
    if any(b <= a for a, b in zip(offsets, offsets[1:])):
        raise ValueError("stop_offsets must increase along the route")

    rows: list[dict] = []
    for window in windows:
        for first in departures_from_first_stop(window):
            base = _minutes(first)
            trip_id = f"F{first[:5].replace(':', '')}"
            for stop_name, offset in stop_offsets:
                row = {
                    "route_id": route_id,
                    "direction": direction,
                    "stop_name": stop_name,
                    "day_type": day_type,
                    "departure_time": _clock(base + offset),
                    "trip_id": trip_id,
                    "is_frequency": True,
                    "headway_min": window.headway_min,
                }
                if operator:
                    row["operator"] = operator
                rows.append(row)
    return rows
