# Gauteng Integration (Rea Vaya, A Re Yeng)

Technical notes for adding Johannesburg's Rea Vaya and Tshwane's A Re Yeng
BRT networks as a second region. For general project information, see
[README.md](README.md).

**Status:** Phase 1 (groundwork) is built. The region is **off** in
production (`GAUTENG_ENABLED` unset), so halte.co.za behaves exactly as
before. No Gauteng timetable data is loaded yet.

## Why regions

All networks share one DuckDB database, tagged by the `operator` column.
Journey search joins trips by **stop name**, and names repeat between cities
(Cape Town and Johannesburg both have a "Civic Centre"). A region groups the
operators of one metro area, and every query is limited to the active
region's operators, so a Cape Town search can never board a Johannesburg bus.

| Region | Operators |
|--------|-----------|
| `cape-town` (default) | `myciti`, `uct`, `metrorail` |
| `gauteng` | `reavaya`, `areyeng` |

The map lives in [`regions.py`](regions.py) (no third-party imports, so the
FastAPI app, `journey.py`, `system_map.py` and the Streamlit app all use it).

### Rules

- Every SQL filter on `operator` goes through `regions.operator_clause()`,
  which always emits an explicit `operator IN (...)` list. The network value
  `both` means "every operator in the active region", never "no filter".
- A specific `?operator=` implies its region, so `?operator=reavaya` works
  without `region=`. An operator from a different region than the active one
  reads as the whole active region, so a stale link cannot mix cities.
- Route ids are the join key across tables, so Gauteng route ids carry a
  prefix: `RV-` (Rea Vaya) and `ARY-` (A Re Yeng), like Metrorail's `MR-`.
  `etl/load_db.load()` refuses unprefixed ids **before** deleting any rows.
- Gauteng routes have their own colour palettes (`GAUTENG_COLORS` in
  `system_map.py`) with their own slot counters, so loading Gauteng never
  shifts a Cape Town route's colour. All pass WCAG AA under white text.

## Choosing the region per request

`fastapi_app/services/region.py`, first match wins:

1. `gauteng_enabled` off: always Cape Town.
2. An explicit `?region=` naming a known region.
3. A specific `?operator=` implies its region.
4. The `halte_region` cookie (set when a page is opened with `?region=`).
5. Cape Town.

Cape Town links keep their old shape: `region=` is only added to links for a
non-default region.

## UI

- **Region switch:** a segmented control in the header (Cape Town | Gauteng),
  rendered only while `gauteng_enabled` is on. Each option links to
  `/search?region=<slug>`.
- **Network filter:** built from the region (`regions.network_options`):
  Cape Town shows All, MyCiTi, UCT, Metrorail; Gauteng shows All, Rea Vaya,
  A Re Yeng.
- **Stop search, "Use my location", stop boards, results and journey
  links** all carry the region. The page scripts send `region=` to
  `/api/stops` and `/api/stops/locations`.
- **Network map:** the map iframe calls `/api/map/network` without
  parameters, so it follows the region cookie. Framing the map on Gauteng is
  Phase 4.

## Frequency services

Gauteng trunk routes may be published as "every N minutes" rather than a
per-stop timetable. `departures` has two columns for this, added by the
idempotent migrations in `etl/load_db.py`:

| Column | Meaning |
|--------|---------|
| `is_frequency` | `TRUE` when the row was expanded from a published frequency |
| `headway_min` | the published frequency in minutes |

`etl/frequency.py` expands a window into rows so journey search can still
pair legs. It **requires** per-stop running times from the source and
refuses to guess them: without them every stop would get the same minute.
The UI must show "Every N min" for these rows, never the minutes as if
printed; that display is built in Phase 2, against the real data.

## Data sources

Neither operator publishes an open GTFS feed, and the build sandbox cannot
reach their websites, so the source files are downloaded by hand and
committed under `data/reavaya_raw/` and `data/areyeng_raw/`. No departure
time is loaded unless it comes from an operator's published source.

| Data | Source |
|------|--------|
| Rea Vaya timetables | reavaya.org.za route timetables (PDF or saved page) |
| A Re Yeng timetables | City of Tshwane / A Re Yeng timetables |
| Stop names and coordinates | OpenStreetMap (ODbL: attribute OpenStreetMap contributors) |

### OpenStreetMap stop export

Paste into [overpass-turbo.eu](https://overpass-turbo.eu), run, then
Export → raw data (JSON), and save as `data/gauteng/osm_brt.json`:

```
[out:json][timeout:180];
area["name"="Gauteng"]["admin_level"="4"]->.gp;
relation["type"="route"]["route"="bus"]["network"~"Rea Vaya|A Re Yeng|Areyeng",i](area.gp)->.routes;
.routes out body;
(node(r.routes); way(r.routes););
out center tags;
```

Route relations give each route's stop order; the nodes give names and
coordinates. Stops are matched to timetable names by hand-checked name
matching; unmatched stops still work in search and boards.

### Permission

Before the region goes public, email Rea Vaya (City of Johannesburg
Transport) and A Re Yeng (City of Tshwane Roads and Transport), as was done
for MyCiTi: what Halte is, that it is a free hobby project, that it shows
their published times with a link back, and an offer to remove anything on
request.

## Phases

| Phase | Scope | Gate |
|-------|-------|------|
| 1. Groundwork (done) | Regions, operators, frequency columns, region-scoped queries, switch behind a flag | Full suite passes; Cape Town unchanged |
| 2. Rea Vaya data | `etl/scrape_reavaya.py` from the attached files; stops and coordinates; frequency display | Five journeys match the source by hand |
| 3. A Re Yeng data | `etl/scrape_areyeng.py` from the attached files | Five journeys match; no stop-name clash with Rea Vaya |
| 4. Launch | Permission emails, map framing, landing line, `GAUTENG_ENABLED=true` on Render | Permission reply or no objection |

## Turning it on locally

```
GAUTENG_ENABLED=true uvicorn fastapi_app.main:app --reload
```

## Testing

`tests/test_regions.py` loads a MyCiTi route and synthetic Rea Vaya routes
that share a stop called "Civic Centre" (made-up test times, not real data)
and covers:

- region and operator resolution, explicit `IN (...)` clauses
- route id prefixes, and the loader refusing bad ids before deleting rows
- direct and transfer search never crossing regions
- Cape Town route colours unchanged by Gauteng routes
- frequency expansion: inclusive windows, flags, running times required
- the web app with the flag off (no switch, no leak) and on (switch, network
  options, cookie, region-scoped API, stop board, links keep the region)
