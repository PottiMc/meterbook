"""FastAPI application."""

from __future__ import annotations

import asyncio
import contextlib
import html
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import router
from .backup_api import router as backup_router
from .db import Database
from .csv_api import router as csv_router
from .ha_api import router as ha_router
from .household_api import router as household_router
from .onboarding_api import router as onboarding_router
from .reminder_api import router as reminder_router
from .weather_api import router as weather_router
from .ha.scheduler import loop as ha_loop
from .security import AccessGuard, allowed_clients, allowed_hosts


# a path of this site: no scheme, no "//host", no backslash, quotes or spaces
_PREFIX = re.compile(r"^(/[A-Za-z0-9._~%!$&'()*+,;=:@-]+)+/?$")


def ingress_prefix(forwarded_prefix: str | None, ingress_path: str | None) -> str:
    """The path the app is served under, without the trailing slash ("" at the root).

    Home Assistant 2026.12 sends ``X-Forwarded-Prefix``; the older ``X-Ingress-Path`` has the same
    value and goes away in 2027.12. Only one of them is used. Releases before 2026.12 pass on an
    ``X-Forwarded-Prefix`` the client sent, so anything but a plain path of this site is ignored.
    """
    value = forwarded_prefix if forwarded_prefix else ingress_path
    value = (value or "").strip()
    return value.rstrip("/") if _PREFIX.match(value) and not value.startswith("//") else ""


class ImmutableStaticFiles(StaticFiles):
    """Build assets carry a content hash in their name: the browser may keep them for good."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def create_app(database_url: str | None = None, run_scheduler: bool | None = None) -> FastAPI:
    if run_scheduler is None:
        run_scheduler = os.environ.get("METERBOOK_SCHEDULER", "1") != "0"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(ha_loop(app.state.db)) if run_scheduler else None
        yield
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="Meterbook", version=__version__, lifespan=lifespan)
    # statistics of years of daily readings are several 100 KB of JSON; compressed a tenth of it
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    # outermost: who may talk to the server at all, cross-site requests, body size, headers
    app.add_middleware(AccessGuard, clients=allowed_clients(), hosts=allowed_hosts())
    @app.exception_handler(OverflowError)
    async def number_too_large(request: Request, exc: OverflowError):
        # a whole number past 64 bits (an id, a count) reached SQLite: bad input, not a server error
        if "too large to convert to SQLite" not in str(exc):
            raise exc
        return JSONResponse({"detail": "A number is too large"}, status_code=422)

    app.state.db = Database(database_url)
    app.state.db.create_all()
    app.include_router(router)
    app.include_router(ha_router)
    app.include_router(csv_router)
    app.include_router(weather_router)
    app.include_router(household_router)
    app.include_router(onboarding_router)
    app.include_router(backup_router)
    app.include_router(reminder_router)

    @app.get("/api/health")
    def health():
        """For the Supervisor's watchdog and Docker: 503 when the database does not answer."""
        if not app.state.db.healthy():
            return JSONResponse({"status": "database_error", "version": __version__}, status_code=503)
        return {"status": "ok", "version": __version__}

    static_dir = Path(os.environ.get("METERBOOK_STATIC_DIR", Path(__file__).parents[3] / "frontend" / "dist"))
    if static_dir.is_dir():
        app.mount("/assets", ImmutableStaticFiles(directory=static_dir / "assets"), name="assets")

        def index(request: Request) -> HTMLResponse:
            # Behind Home Assistant ingress the app lives under a path prefix; a <base>
            # tag lets the frontend resolve relative URLs (assets, api/) against it.
            prefix = ingress_prefix(request.headers.get("X-Forwarded-Prefix"), request.headers.get("X-Ingress-Path"))
            page = (static_dir / "index.html").read_text(encoding="utf-8")
            base = f'<base href="{html.escape(prefix, quote=True)}/">'
            page = page.replace("<head>", f"<head>\n    {base}", 1)
            return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str, request: Request):
            if path == "api" or path.startswith("api/"):
                # an unknown API route is an error, not the app page (the client would fail parsing HTML as JSON)
                raise HTTPException(404, "Not found")
            candidate = (static_dir / path).resolve()
            if path and candidate.is_file() and static_dir.resolve() in candidate.parents:
                return FileResponse(candidate)
            return index(request)

    return app
