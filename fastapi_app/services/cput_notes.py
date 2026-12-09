"""
fastapi_app/services/cput_notes.py — CPUT Shuttle Route Notes
==============================================================
Static disclaimer and footnotes for CPUT shuttle timetables.

The CPUT data was transcribed from scanned JPG images published on Issuu
in June 2023. Times have not been verified against a live source and may
have changed since publication.
"""

DISCLAIMER_HTML = (
    'Timetable published <strong>June 2023</strong> by CPUT. '
    'Times may have changed. '
    '<a href="https://www.cput.ac.za/student/campus-life/shuttle-services-transport" '
    'target="_blank" rel="noopener">Check the CPUT website for current schedules.</a>'
)

DISCLAIMER_TEXT = (
    "Timetable published June 2023 by CPUT. Times may have changed. "
    "https://www.cput.ac.za/student/campus-life/shuttle-services-transport"
)

# Per-route notes surfaced in search results and departure boards.
# Keyed by route_id.
ROUTE_NOTES: dict[str, str] = {
    "CPUT007": (
        "First morning trip from Orchard (06:20) rather than Granger Bay. "
        "One inbound trip at 14:00 travels via Cape Suites."
    ),
    "CPUT008": (
        "Two parallel shuttle services: one at :00/:30 intervals and a second at :15/:45. "
        "The :15/:45 service ends at 18:15; the :00/:30 service runs until 22:00."
    ),
    "CPUT009": (
        "Inter-campus shuttle. First trip from Bellville and 16:00 from CT travel via GSH area."
    ),
    "CPUT019": (
        "Three overlapping services: full Ruskin ↔ CT via Roland Campus; "
        "short CT → Roland Campus only; and short Roland Campus → CT only."
    ),
    "CPUT023": (
        "First morning trip at 06:30 starts from Orchard before the main St Peters service."
    ),
    "CPUT026": (
        "Unusual schedule: 12 outbound trips throughout the day but only 3 inbound trips "
        "(19:30, 21:00, 22:00). Students are expected to use other transport to return "
        "to Toplin House during the day."
    ),
    "CPUT028": (
        "Inter-campus shuttle between Bellville and Wellington campuses. "
        "First outbound at 06:45 (not 06:30). Approximately 2-hour headway."
    ),
}


def get_route_note(route_id: str) -> str | None:
    """Return the note string for a given CPUT route_id, or None."""
    return ROUTE_NOTES.get(route_id)
