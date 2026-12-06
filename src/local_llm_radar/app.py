"""FastAPI application and read-only JSON API."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from local_llm_radar import __version__
from local_llm_radar.config import Settings
from local_llm_radar.models import NodeSnapshot, utc_iso
from local_llm_radar.radar import Radar
from local_llm_radar.ranking import aggregate_models, suggest_node

logger = logging.getLogger("local_llm_radar")
STATIC_DIR = Path(__file__).with_name("static")

STATUSES = ("online", "offline", "unauthorized", "unsupported")

LATENCY_NOTE = (
    "latency_ms is the health/list request time, not inference speed or "
    "throughput."
)


def build_dashboard(
    snapshots: list[NodeSnapshot],
    *,
    demo: bool,
    refresh_interval_seconds: int,
    request_timeout_seconds: float,
) -> dict[str, Any]:
    """Build the stable JSON shape consumed by the vanilla JS dashboard."""

    counts = {status: 0 for status in STATUSES}
    for snapshot in snapshots:
        if snapshot.status in counts:
            counts[snapshot.status] += 1

    models = aggregate_models(snapshots)
    loaded_names = {
        entry["name"].casefold() for entry in models if entry["loaded_on"]
    }
    gpu_nodes = sum(
        1 for node in snapshots if node.gpu is not None and node.gpu.available
    )

    summary = {
        "total": len(snapshots),
        **counts,
        "models": len(models),
        "loaded_models": len(loaded_names),
        "gpu_nodes": gpu_nodes,
    }

    return {
        "generated_at": utc_iso(),
        "demo": demo,
        "version": __version__,
        "read_only": True,
        "refresh_interval_seconds": refresh_interval_seconds,
        "request_timeout_seconds": request_timeout_seconds,
        "latency_note": LATENCY_NOTE,
        "summary": summary,
        "models": models,
        "nodes": [snapshot.to_dict() for snapshot in snapshots],
    }


def create_app(
    settings: Settings | None = None,
    *,
    demo: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    if not demo and settings is None:
        raise ValueError("settings are required unless demo mode is enabled")

    app = FastAPI(
        title="Local LLM Radar",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    radar = Radar(settings, demo=demo, transport=transport)
    app.state.radar = radar
    app.state.demo = demo

    refresh_interval = 10 if demo else int(settings.refresh_interval_seconds)  # type: ignore[union-attr]
    timeout = 5.0 if demo else float(settings.request_timeout_seconds)  # type: ignore[union-attr]

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
            "object-src 'none'; base-uri 'none'; form-action 'none'; "
            "frame-ancestors 'none'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path == "/":
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "demo": demo,
            "read_only": True,
        }

    @app.get("/api/dashboard")
    async def dashboard(refresh: bool = False) -> dict[str, Any]:
        snapshots = await radar.snapshots(force=refresh)
        return build_dashboard(
            snapshots,
            demo=demo,
            refresh_interval_seconds=refresh_interval,
            request_timeout_seconds=timeout,
        )

    @app.get("/api/suggestions")
    async def suggestions(
        model: str = Query(min_length=1, max_length=200),
    ) -> dict[str, Any]:
        snapshots = await radar.snapshots()
        return suggest_node(snapshots, model, demo=demo)

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        # Never return exception internals: they can contain configuration or
        # transport details. The UI only needs a generic, actionable failure.
        logger.error("unhandled request error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "internal error"})

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
