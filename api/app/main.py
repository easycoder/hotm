"""Here On The Map — the API.

Reads are open; writes and account actions are POSTs with a signed session
cookie, because the AllSpeak browser runtime's REST vocabulary is GET/POST
only. The routers live in `pins.py`, `auth.py` and the third-party read
surface in `public.py`.
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import api_tokens, api_v1, auth, db, media, messages, pins, public, reports, usage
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
    description=(
        "Pins, stories, photographs and accounts for Here On The Map. "
        "The unauthenticated read API for third parties lives under `/public`."
    ),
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
    if request.url.path.startswith(("/auth", "/pins", "/tags", "/admin", "/messages", "/reports", "/public", "/v1")) or \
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


@app.middleware("http")
async def public_cors(request: Request, call_next):
    """Let any origin read `/public`, without the session cookie.

    The app's own CORS policy is exact-origin and credentialed, because the
    UI and the API share a cookie. The public endpoints are different: they
    are unauthenticated, so the safe and useful answer is `*`. This wrapper
    is outermost, which means it can answer a preflight itself and set the
    header even when the inner CORS middleware would ignore that origin.
    """
    if not request.url.path.startswith("/public"):
        return await call_next(request)

    if request.method == "OPTIONS":
        response = Response(status_code=204)
    else:
        response = await call_next(request)

    # The public pages use `rest get`, which always asks the browser to send
    # credentials. Echo the calling origin rather than `*`, so a credentialed
    # browser request is accepted; the public routes never read the session, so
    # allowing credentials exposes no more than the public data already does.
    origin = request.headers.get("origin") or ""
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    else:
        response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Accept"
    response.headers["Access-Control-Max-Age"] = "86400"
    return response


settings.media_dir.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")

app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(api_tokens.router, prefix="/auth/tokens", tags=["api-tokens"])
app.include_router(api_v1.router, prefix="/v1", tags=["api-v1"])
app.include_router(pins.router, tags=["pins"])
app.include_router(media.router, tags=["media"])
app.include_router(messages.router, tags=["messages"])
app.include_router(reports.router, tags=["reports"])
app.include_router(public.router, prefix="/public", tags=["public"])


@app.get("/health", response_model=Health)
def health(conn: DB) -> Health:
    count = conn.execute("SELECT count(*) FROM pins").fetchone()[0]
    return Health(ok=True, pins=count, database="sqlite")


@app.get("/admin/usage")
def admin_usage(_admin: Admin, conn: DB) -> dict:
    return usage.report(conn)


@app.get("/admin/pin-conflicts")
def admin_pin_conflicts(
    _admin: Admin,
    conn: DB,
    status: str = "open",
    limit: int = 50,
) -> list[dict]:
    """The review queue for create attempts that found an existing pin.

    Candidate payloads are included because an administrator has to compare
    them; the write API never returns another owner's details.
    """
    limit = max(1, min(limit, 200))
    rows = conn.execute(
        """
        SELECT c.*, u.email AS user_email, t.name AS token_name
          FROM pin_conflicts c
          JOIN users u ON u.id = c.user_id
          LEFT JOIN api_tokens t ON t.id = c.token_id
         WHERE c.status = ?
         ORDER BY c.created_at DESC, c.id DESC
         LIMIT ?
        """,
        (status, limit),
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        try:
            item["candidate"] = json.loads(item.get("candidate_json") or "{}")
        except json.JSONDecodeError:
            item["candidate"] = {}
        item.pop("candidate_json", None)
        result.append(item)
    return result


@app.get("/")
def root(request: Request) -> dict[str, str]:
    return {
        "name": "Here On The Map API",
        "docs": str(request.url_for("swagger_ui_html")),
        "health": str(request.url_for("health")),
        "public_pins": str(request.url_for("public_pins")),
    }
