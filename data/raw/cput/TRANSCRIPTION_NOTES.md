# CPUT Shuttle Timetable — Transcription Notes

**Source:** Scanned JPG images published by CPUT on Issuu, June 2023.  
**Issuu URL:** https://www.issuu.com/capetechpub/docs/shuttle_timetables_2023  
**Images at:** `data/raw/cput/cput-shuttle-timetables/`  
**Transcribed:** 2026-12-07

---

## Ambiguities and data quality issues flagged during transcription

### CPUT007 — Granger Bay (4-page timetable)

- Page 2 of the Granger Bay section appeared blank (no timetable data visible).
- Pages 1, 3, and 4 contain two overlapping schedule patterns printed side-by-side.
  - **Interpretation:** The two columns represent two alternating trip sets rather than separate routes.
  - Both sets were merged into deduplicated outbound/inbound time lists.
- First morning outbound trip (06:20) departs from Orchard, not Granger Bay — noted in `cput_notes.py`.

### CPUT008 — Harfield

- Two distinct timetable tables appear on the same page:
  - Service A: :00 and :30 intervals, runs until 22:00.
  - Service B: :15 and :45 intervals, runs until 18:15.
- **Interpretation:** Two parallel shuttle services, not two separate routes.
- Both services were merged into one combined sorted time list.
- The earlier cutoff for Service B is flagged in `cput_notes.py`.

### CPUT009 — Intercampus (Bellville ↔ CT)

- The Issuu PDF displays two identical side-by-side columns for some time slots.
- **Interpretation:** A PDF formatting artifact (duplicate print columns), not two separate services.
- One set of times was used; the duplicate column discarded.
- First trip from Bellville and 16:00 from CT travel via the GSH area — noted in `cput_notes.py`.

### CPUT010 — Melade

- The 07:30 outbound trip appears to be missing from the scanned image (possible print cutoff or omission in source PDF).
- A time that read as "07:08" on the scan was interpreted as a typo for "07:00" — corrected in data.
- **Status:** Flagged; times as transcribed may differ by one trip.

### CPUT019 — Ruskin Street

- Three overlapping service patterns on a single page:
  1. Full: Ruskin Street ↔ CT via Roland Campus
  2. Short outbound: CT → Roland Campus only
  3. Short inbound: Roland Campus → CT only
- All three patterns merged into outbound/inbound time lists per stop.
- Noted in `cput_notes.py`.

### CPUT023 — St Peters

- An early 06:30 trip from Orchard (before the main St Peters service begins) is included in the data.
- May not be part of the standard St Peters route — flagged in `cput_notes.py`.

### CPUT024 — Vogue House

- Outbound: the 09:30 trip appears missing from the scan (possible print omission).
- Inbound: an extra 20:30 trip appears that is not in the standard pattern for comparable routes.
- Both anomalies transcribed as-is from the image.

### CPUT026 — Toplin House Res

- Unusual asymmetric schedule: 12 outbound trips throughout the day, only 3 inbound trips (19:30, 21:00, 22:00).
- Students are expected to use other transport for daytime returns.
- Transcribed exactly as printed; not corrected.

### CPUT028 — Wellington (inter-campus)

- Inter-campus shuttle between CPUT Bellville and CPUT Wellington campuses.
- First outbound trip is at 06:45, not the 06:30 used by most comparable routes — transcribed as printed.
- Approximately 2-hour headway with limited total trips.

---

## Routes with no ambiguities

The following 20 routes were transcribed without issues. Times read cleanly from the scanned images and match expected patterns:

CPUT001 (belpark), CPUT002 (cape-suites), CPUT003 (catsville), CPUT004 (de-goede),
CPUT005 (ewr), CPUT006 (ellie-house), CPUT011 (kruskal), CPUT012 (mowbray),
CPUT013 (nmj), CPUT014 (orchard-bellville), CPUT015 (orchard-d6), CPUT016 (park-central),
CPUT017 (plein-via-president), CPUT018 (regkam), CPUT020 (sheriff-house),
CPUT021 (southern-life), CPUT022 (st-peters), CPUT025 (student-junction),
CPUT027 (theresa-court)

---

## General notes

- All routes appear weekday-only. No day-type labels (Saturday/Sunday/Public Holiday) were visible on any image page.
- Coordinates for all CPUT stops are set to `null` — no geocoding was performed. The source is scanned timetables, not a spatial dataset.
- Route names and stop names are taken from the headings printed on the timetable pages. Some stop names may differ from local street-level signage.
- The official CPUT shuttle page for updated schedules: https://www.cput.ac.za/student/campus-life/shuttle-services-transport
