"""FastAPI application."""

from __future__ import annotations

import asyncio
import contextlib
import html
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from .api import router
from .db import Database
from .csv_api import router as csv_router
from .ha_api import router as ha_router
from .household_api import router as household_router
from .onboarding_api import router as onboarding_router
from .weather_api import router as weather_router
from .ha.scheduler import loop as ha_loop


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

    app = FastAPI(title="Meterbook", version="0.3.0", lifespan=lifespan)
    # statistics of years of daily readings are several 100 KB of JSON; compressed a tenth of it
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    app.state.db = Database(database_url)
    app.state.db.create_all()
    app.include_router(router)
    app.include_router(ha_router)
    app.include_router(csv_router)
    app.include_router(weather_router)
    app.include_router(household_router)
    app.include_router(onboarding_router)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    static_dir = Path(os.environ.get("METERBOOK_STATIC_DIR", Path(__file__).parents[3] / "frontend" / "dist"))
    if static_dir.is_dir():
        app.mount("/assets", ImmutableStaticFiles(directory=static_dir / "assets"), name="assets")

        def index(request: Request) -> HTMLResponse:
            # Behind Home Assistant ingress the app lives under a path prefix; a <base>
            # tag lets the frontend resolve relative URLs (assets, api/) against it.
            prefix = request.headers.get("X-Ingress-Path", "").rstrip("/")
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
