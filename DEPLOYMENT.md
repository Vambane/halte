# Deployment Guide — MyCiTi Bus Timetable

Production is **FastAPI + Jinja** (`fastapi_app/`) on Render. The timetable logic it uses lives in `halte/core/`.

---

## Cold start / DuckDB boot pin (required reading)

Cold start must **not** run a full PDF ETL. The process rebuilds DuckDB from committed Parquet snapshots.

| Item | Value |
|------|--------|
| Start command | `uvicorn fastapi_app.main:app --host 0.0.0.0 --port $PORT --no-server-header` |
| Snapshot path | `data/snapshot/*.parquet` (routes, stops, departures, timetables, scrape_log, …) |
| Runtime DB | `data/myciti.duckdb` — **rebuilt on boot** by `fastapi_app/dependencies.py` → `_ensure_database` when missing |
| Fail-loud | If the `.duckdb` file and the snapshot directory are both missing, startup raises `FileNotFoundError` — do **not** serve empty boards |
| Health | `GET /health` — fast JSON (`status`, `version`, `db_ready`, `scraped_at`); non-200 / `degraded` when DB/snapshot missing; never blocks on ETL |

`scraped_at` for the trust strip and `/health` comes from `scrape_log.finished_at` (latest successful ETL). If absent, the UI shows an honest “unknown — run ETL to refresh” (never a fake date).

---

## Render (live)

**Source of truth: the Render dashboard.** The live services were created in
the dashboard, not from a Blueprint, so there is no `render.yaml` in the repo
(an earlier one described settings the live service did not have). Change
settings in the dashboard and update this table to match.

Two web services in the Render workspace deploy this repository from `main`
on every commit. Their settings as read from Render on 13 Dec 2026:

| Setting | `myciti-bus-timetable` | `mycity-bus-schedule` |
|---|---|---|
| Plan | Starter (0.5 CPU, 512 MB) | Free |
| Region | Frankfurt | Frankfurt |
| Branch / auto-deploy | `main`, on every commit | `main`, on every commit |
| Build command | `pip install -r requirements.txt` | `pip install -r requirements.txt` |
| Start command | `uvicorn fastapi_app.main:app --host 0.0.0.0 --port $PORT` | same |
| Health check path | none set | none set |
| Instances | 1 | 1 |

Which of the two serves halte.co.za is set under each service's custom
domains in the dashboard.

Environment variables the app reads. Set them in the dashboard, never in the
repo; this list says what each does, not which are set on the live services:

- `PYTHON_VERSION=3.11`
- `UVICORN_SERVER_HEADER=false` hides the `Server: uvicorn` banner, since the start command above has no `--no-server-header`.
- `ESP_API_KEY` (optional) for the live load-shedding stage.
- `FEEDBACK_EMAIL` (optional) shows the "Report a wrong time" link.
- `RATE_LIMIT_PER_MINUTE` (optional, default 120) for `/search` and `/api/*`; `0` turns the limit off.
- `ENABLE_DOCS=true` (optional) turns /docs, /redoc and /openapi.json back on.

Render installs only `requirements.txt`. The scraping packages are in
`requirements-etl.txt`, which only the refresh workflow and CI install.

A free instance naps when idle, so the first visit after a quiet spell is a
cold start; `/health` and the page shell answer once the process is up.

---

## Railway (parked)

**Product note (Oct 2026):** Railway deploy is **parked** by product. Keep these notes accurate for the day it is unpaused.

1. https://railway.app → New Project → Deploy from GitHub repo  
2. Start command: `uvicorn fastapi_app.main:app --host 0.0.0.0 --port $PORT --no-server-header`  
3. Ensure `data/snapshot/*.parquet` is in the deployed tree (committed in repo).  
4. Optional env: `ESP_API_KEY` for the live load-shedding stage.  
5. Settings → Generate Domain. Probe `GET /health` until `status=ok` and `db_ready=true`.

---

## Fly.io (not set up)

```bash
fly auth login
fly launch   # accept defaults; region near Cape Town / Johannesburg
fly deploy
```

Use the same uvicorn start command and snapshot path.

---

## Pre-deploy checklist

```bash
# Local smoke (uses snapshot → DuckDB boot path)
uvicorn fastapi_app.main:app --port 8000 --reload

curl -s localhost:8000/health
# expect: {"status":"ok","version":"2.0.0","db_ready":true,"scraped_at":"..."}

# Open search chrome (From / To above the fold) + trust strip after a search
open http://localhost:8000
```

Also see `qa/live-smoke-checklist.md` once a public host is live.

---

## After deploy

1. `GET /health` → `status=ok`, `db_ready=true`  
2. Homepage shows search chrome immediately (not blank white)  
3. Journey results and stop boards show Compliance trust lines 1–3; footer shows sources (line 5)  
4. Sample journey (e.g. Camps Bay → Civic Centre) returns rows or an explicit empty state  

---

## Troubleshooting

**App won't start / loud error about snapshot**  
→ Ensure `data/snapshot/*.parquet` is deployed. Do not expect PDF scraping on cold start.

**`/health` returns 503 / `degraded`**  
→ Database connection or `scrape_log` missing. Check logs for `_ensure_database` / DuckDB errors.

**Slow first load on free tier**  
→ Process spin-up, then snapshot→DuckDB rebuild. Later requests reuse the open connection. Honest wake copy appears when `db_ready` is false.

**Static files missing**  
→ `fastapi_app/main.py` mounts `/static` from `fastapi_app/static/`.

---

## Updating timetable data

Run ETL locally (or in CI), refresh Parquet snapshots, commit:

```bash
python run_etl.py
# confirm data/snapshot/*.parquet updated, then commit
```

Hosts rebuild `.duckdb` from those snapshots on next cold start.

---

**Questions?** FastAPI deployment: https://fastapi.tiangolo.com/deployment/
