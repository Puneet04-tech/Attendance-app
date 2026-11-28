"""FastAPI application entry point.

Serves the JSON API under ``/api`` and the built React PWA everywhere else.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeoutError

from . import __version__
from .config import settings
from .db import init_db, session_scope
from .resilience import DatabaseBusy
from .routes import accounts, auth_routes, me, scan, sessions
from .seed import seed_demo_data

logger = logging.getLogger("attendance")
STATIC_DIR = Path(settings.static_dir)
INDEX_FILE = STATIC_DIR / "index.html"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.secret_key.startswith("dev-insecure"):
        logger.warning(
            "Using the default SECRET_KEY — set a real one in .env before deploying."
        )
    init_db()
    if settings.demo_seed:
        with session_scope() as db:
            if seed_demo_data(db):
                logger.info("Seeded demo teacher, courses and a 150-student roster")
    yield


app = FastAPI(
    title="QR Attendance API",
    version=__version__,
    description="Rotating-QR class attendance for VIT Bhopal.",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_routes.router)
app.include_router(accounts.router)
app.include_router(sessions.router)
app.include_router(scan.router)
app.include_router(me.router)

BUSY_DETAIL = "The server is busy — please try again in a moment."


@app.exception_handler(DatabaseBusy)
async def database_busy(_request: Request, _exc: Exception) -> JSONResponse:
    """Exhausted retries are a 503 the client can retry, never a 500."""
    return JSONResponse(
        {"detail": BUSY_DETAIL}, status_code=503, headers={"Retry-After": "2"}
    )


@app.exception_handler(OperationalError)
async def database_unavailable(_request: Request, exc: Exception) -> JSONResponse:
    """A dropped/unreachable connection anywhere else degrades the same way."""
    logger.warning("Database unavailable: %s", exc)
    return JSONResponse(
        {"detail": BUSY_DETAIL}, status_code=503, headers={"Retry-After": "2"}
    )


@app.exception_handler(PoolTimeoutError)
async def pool_exhausted(_request: Request, exc: Exception) -> JSONResponse:
    """No free pooled connection is a load spike, not a bug: still a 503."""
    logger.warning("Connection pool exhausted: %s", exc)
    return JSONResponse(
        {"detail": BUSY_DETAIL}, status_code=503, headers={"Retry-After": "2"}
    )


@app.get("/api/health", tags=["meta"])
def health() -> dict:
    return {
        "status": "ok",
        "version": __version__,
        "database": settings.database_url.split("://", 1)[0],
        "cache": "redis" if settings.redis_url else "memory",
        "step_seconds": settings.step_seconds,
        "valid_steps": settings.valid_steps,
        "login_rate_per_minute": settings.login_rate_per_minute,
        "dev_auth": settings.dev_auth,
        "google_configured": bool(settings.google_client_id),
    }


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa(full_path: str):
    """Serve the built PWA, falling back to index.html for client routes."""
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found")

    if full_path:
        candidate = (STATIC_DIR / full_path).resolve()
        try:
            candidate.relative_to(STATIC_DIR.resolve())
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found") from None
        if candidate.is_file():
            return FileResponse(candidate)

    if INDEX_FILE.is_file():
        return FileResponse(INDEX_FILE)

    return HTMLResponse(
        "<h1>QR Attendance API</h1><p>The web app has not been built yet. "
        "Run <code>cd web &amp;&amp; bun install &amp;&amp; bun run build</code>, "
        "or run the Vite dev server and open http://127.0.0.1:5173.</p>"
        "<p>API docs: <a href='/api/docs'>/api/docs</a></p>",
        status_code=200,
    )
