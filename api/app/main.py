"""Here On The Map — the public API.

Reads are open; writes and account actions are POSTs with a signed session
cookie, because the AllSpeak browser runtime's REST vocabulary is GET/POST
only. The routers live in `pins.py` and `auth.py`.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import auth, db, media, messages, pins, reports, usage
from .config import settings
from .deps import Admin, DB
from .models import Health

@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="Here On The Map API",
    version="0.2.0",
    description="Pins, stories, photographs and accounts for Here On The Map.",
    lifespan=lifespan,
)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret,
    same_site="lax",
    https_only=settings.https_only,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ui_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

@app.middleware("http")
async def count_traffic(request: Request, call_next):
    """Count every request for the traffic table, but never fail one for it."""
    response = await call_next(request)
    # Live data must not be served from a browser cache: a story saved a
    # moment ago has to be the one the editor opens next. Uploaded media keeps
    # its own long cache headers.
    if request.url.path.startswith(("/auth", "/pins", "/tags", "/admin", "/messages", "/reports")) or \
            request.url.path == "/health":
        response.headers["Cache-Control"] = "no-store"
    try:
        length = int(response.headers.get("content-length") or 0)
    except (TypeError, ValueError):
        length = 0
    try:
        usage.record_request(request.url.path, response.status_code, length)
    except Exception:  # noqa: BLE001 - telemetry must not break a request
        pass
    return response


settings.media_dir.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")

app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(pins.router, tags=["pins"])
app.include_router(media.router, tags=["media"])
app.include_router(messages.router, tags=["messages"])
app.include_router(reports.router, tags=["reports"])


@app.get("/health", response_model=Health)
def health(conn: DB) -> Health:
    count = conn.execute("SELECT count(*) FROM pins").fetchone()[0]
    return Health(ok=True, pins=count, database="sqlite")


@app.get("/admin/usage")
def admin_usage(_admin: Admin, conn: DB) -> dict:
    return usage.report(conn)


@app.get("/")
def root(request: Request) -> dict[str, str]:
    return {
        "name": "Here On The Map API",
        "docs": str(request.url_for("swagger_ui_html")),
        "health": str(request.url_for("health")),
    }
