"""FastAPI application entry point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from .config import settings
from .routers import (
    analytics,
    assistant,
    auth,
    businesses,
    products,
    purchase_orders,
    sales,
    suppliers,
    team,
)
from . import migrate
from .database import SessionLocal, engine
from .services import demo

log = logging.getLogger("chaincast")

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Browsers only send custom headers cross-site after a CORS preflight, which the
# allowlist rejects; together with SameSite cookies this blocks cross-site request forgery.
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "chaincast"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    ),
}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    migrate.upgrade(engine)
    with SessionLocal() as db:
        demo.cleanup_expired(db)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="ChainCast AI API",
        version="1.0.0",
        description="Inventory and supply-chain decision intelligence.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", CSRF_HEADER],
    )

    @app.middleware("http")
    async def limits_and_headers(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > settings.max_upload_bytes + 64 * 1024:
            return JSONResponse(status_code=413, content={"detail": "Request body too large"})
        if request.method in UNSAFE_METHODS and request.url.path.startswith("/api/"):
            if not _same_site_request(request):
                return JSONResponse(status_code=403, content={"detail": "Cross-site request blocked"})
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            # Swagger UI loads assets from a CDN, so leave its CSP alone.
            if key == "Content-Security-Policy" and request.url.path.startswith("/api/docs"):
                continue
            response.headers.setdefault(key, value)
        if settings.is_production:
            # Production is served over HTTPS only; tell browsers never to use plain HTTP.
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    @app.exception_handler(IntegrityError)
    async def integrity_error(_request: Request, exc: IntegrityError):
        log.warning("Integrity error: %s", exc.orig)
        return JSONResponse(status_code=409, content={"detail": "The change conflicts with existing data"})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        # Return readable messages without echoing raw input back.
        errors = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err["loc"] if p not in ("body", "query", "path"))
            msg = err["msg"].removeprefix("Value error, ")
            errors.append({"field": loc, "message": msg})
        summary = "; ".join(f"{e['field']}: {e['message']}" if e["field"] else e["message"] for e in errors)
        return JSONResponse(status_code=422, content={"detail": summary, "errors": errors})

    @app.get("/api/health", tags=["system"])
    def health():
        return {"status": "ok", "version": app.version}

    for r in (auth.router, auth.demo_router, businesses.router, team.router, team.public,
              products.router, suppliers.router, sales.router, purchase_orders.router,
              analytics.router, assistant.router):
        app.include_router(r)

    _mount_frontend(app, settings.frontend_dist)
    return app


def _same_site_request(request: Request) -> bool:
    if request.headers.get(CSRF_HEADER, "").lower() != CSRF_VALUE:
        return False
    origin = request.headers.get("origin")
    if not origin or origin in settings.cors_origins:
        return True
    return urlsplit(origin).netloc == request.headers.get("host", "")


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built React app, falling back to index.html for client-side routes."""
    index = dist / "index.html"
    if not index.exists():
        return
    if (dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    root = dist.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


app = create_app()
