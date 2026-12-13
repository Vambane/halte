"""FastAPI application entry point."""
import asyncio
import contextlib
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader

from halte.core.journey import clock_time

from .config import settings
from .dependencies import close_connection_pool, init_connection_pool, is_pool_ready, open_cursor
from .rate_limit import RateLimiter, client_address, is_limited_path
from .routes import api, journey, landing, search, stop, system_map
from .security import (
    HSTS_VALUE,
    build_csp,
    is_https,
    host_refused,
    resolve_allowed_hosts,
    security_headers,
)
from .services.cput_notes import DISCLAIMER_HTML as cput_disclaimer
from .services.cput_notes import get_route_note as cput_route_note
from .services.ls_service import refresh_esp_stage_forever
from .services.metrorail_notes import badge_label
from .services.trust import get_scraped_at_display, get_scraped_at_raw
from .services.uct_notes import uct_notes
from .services.usage import record as record_usage

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper()),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

APP_VERSION = "2.0.0"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Application lifespan events."""
    # Startup
    logger.info("Starting Halte application...")
    init_connection_pool()
    # Requests read the stage this task keeps fresh; none waits on ESP.
    esp_task = asyncio.create_task(refresh_esp_stage_forever())
    yield
    # Shutdown
    logger.info("Shutting down application...")
    esp_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await esp_task
    close_connection_pool()


# Create FastAPI app
app = FastAPI(
    title="Halte",
    description="Journey planning and timetable system for MyCiTi buses in Cape Town",
    version=APP_VERSION,
    lifespan=lifespan,
    # Never serve tracebacks to visitors, whatever the environment says.
    debug=False,
    # Interactive API docs are off in production (they list every endpoint
    # and parameter). Set ENABLE_DOCS=true locally to get /docs back.
    docs_url="/docs" if settings.enable_docs else None,
    redoc_url="/redoc" if settings.enable_docs else None,
    openapi_url="/openapi.json" if settings.enable_docs else None,
)

# Mount static files
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Setup Jinja2 templates
templates_dir = Path(__file__).parent / "templates"
# Auto-escaping stays on. Templates are compiled once and cached; Jinja's
# auto_reload (on by default) still picks up edited files without a restart.
# (cache_size=0 used to recompile the result-card template once per card.)
jinja_env = Environment(
    loader=FileSystemLoader(str(templates_dir)), autoescape=True, auto_reload=True
)
jinja_env.globals["uct_notes"] = uct_notes
jinja_env.globals["cput_disclaimer"] = cput_disclaimer
jinja_env.globals["cput_route_note"] = cput_route_note
# Display times as wall-clock HH:MM (stored overnight times run past 24:00).
jinja_env.filters["clock"] = clock_time
# Route chips in transfer chains: "MR-S" reads as "Southern" (bus ids unchanged).
jinja_env.filters["badge_label"] = badge_label
templates = Jinja2Templates(env=jinja_env)

# Cache-busting version for local static assets: short git SHA on Render,
# otherwise a startup timestamp (changes on every restart).
ASSET_V = (os.environ.get("RENDER_GIT_COMMIT") or "")[:7] or str(int(time.time()))
jinja_env.globals["asset_v"] = ASSET_V
# Footer "Report a wrong time" link; hidden until FEEDBACK_EMAIL is set.
jinja_env.globals["feedback_href"] = (
    f"mailto:{quote(settings.feedback_email, safe='@')}?subject=Halte%20feedback"
    if settings.feedback_email
    else ""
)
app.state.asset_v = ASSET_V


# Per-IP limit on /search and /api/*; on app.state so tests can swap it.
app.state.rate_limiter = RateLimiter(settings.rate_limit_per_minute)


@app.middleware("http")
async def rate_limit(request, call_next):
    """429 with Retry-After once an address goes over its per-minute budget."""
    if is_limited_path(request.url.path):
        wait = app.state.rate_limiter.check(client_address(request))
        if wait is not None:
            logger.info("Rate limited %s", request.url.path)
            return PlainTextResponse(
                "Too many requests. Please wait a moment and try again.",
                status_code=429,
                headers={"Retry-After": str(wait)},
            )
    return await call_next(request)


@app.middleware("http")
async def cache_control_headers(request, call_next):
    """no-cache on HTML and /static so browsers (iOS Safari) always revalidate.

    Static stays no-cache rather than immutable: unversioned /static URLs can
    still be requested, so long-lived caching is not guaranteed safe.
    """
    response = await call_next(request)
    ctype = response.headers.get("content-type", "")
    if request.url.path.startswith("/static/") or ctype.startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache"
    return response

@app.middleware("http")
async def count_usage(request, call_next):
    """One anonymous log line per page view (see services/usage.py)."""
    response = await call_next(request)
    record_usage(request, response.status_code)
    return response


SECURITY_HEADERS = security_headers(build_csp())

# Host allowlist, read from settings once; kept on app.state so tests can vary it.
app.state.allowed_hosts = resolve_allowed_hosts(settings.allowed_hosts)


@app.middleware("http")
async def add_security_headers(request, call_next):
    """Host allowlist, then CSP, anti-framing, nosniff and friends (see security.py)."""
    if host_refused(request, app.state.allowed_hosts):
        logger.info("Refused request for host %r", request.headers.get("host"))
        response = PlainTextResponse("Forbidden", status_code=403)
    else:
        response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if is_https(request):
        response.headers.setdefault("Strict-Transport-Security", HSTS_VALUE)
    return response


# Make templates available globally
app.state.templates = templates

# Register routes
app.include_router(api.router, prefix="/api", tags=["API"])
app.include_router(landing.router, tags=["Landing"])
app.include_router(search.router, tags=["Search"])
app.include_router(stop.router, tags=["Stop"])
app.include_router(system_map.router, tags=["Map"])
app.include_router(journey.router, tags=["Journey"])


@app.get("/.well-known/security.txt", response_class=PlainTextResponse)
async def security_txt():
    """RFC 9116 security contact. Expires rolls forward so it never goes stale."""
    expires = (datetime.now(timezone.utc) + timedelta(days=180)).replace(microsecond=0)
    return "\n".join([
        f"Contact: {settings.security_contact}",
        f"Expires: {expires.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "Preferred-Languages: en",
        "Canonical: https://halte.co.za/.well-known/security.txt",
        "",
    ])


@app.get("/health")
async def health_check():
    """
    Fast health check for deployment monitors.

    Does not run ETL. Returns non-200 / degraded when the DuckDB pool or
    snapshot-backed data is unavailable (fail-loud for empty boards).
    """
    db_ready = is_pool_ready()
    scraped_at = None
    scraped_display = None
    status = "ok"

    if not db_ready:
        status = "degraded"
        body = {
            "status": status,
            "version": APP_VERSION,
            "db_ready": False,
            "scraped_at": None,
        }
        return JSONResponse(status_code=503, content=body)

    try:
        with contextlib.closing(open_cursor()) as conn:
            raw = get_scraped_at_raw(conn)
            scraped_at = raw.isoformat(sep=" ", timespec="seconds") if raw else None
            scraped_display = get_scraped_at_display(conn)
            # Cheap readiness probe — must not touch PDF ETL.
            conn.execute("SELECT 1").fetchone()
        if raw is None:
            status = "degraded"
    except Exception as exc:  # noqa: BLE001
        logger.error("Health check DB probe failed: %s", exc)
        status = "degraded"
        db_ready = False

    body = {
        "status": status,
        "version": APP_VERSION,
        "db_ready": db_ready,
        "scraped_at": scraped_at,
        "scraped_at_display": scraped_display,
    }
    if status != "ok":
        return JSONResponse(status_code=503, content=body)
    return body


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "fastapi_app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.reload,
        log_level=settings.log_level.lower(),
        server_header=False,
    )
