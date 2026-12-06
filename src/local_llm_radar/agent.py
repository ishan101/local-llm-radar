"""Optional local GPU agent.

Run with::

    python -m local_llm_radar.agent --port 8766

The default bind address is loopback. If you deliberately bind this agent to a
private network interface, secure it with your own network controls or TLS
termination; the agent itself has no authentication and exposes GPU totals
only.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any, Callable

import uvicorn
from fastapi import FastAPI, Request

from local_llm_radar import __version__
from local_llm_radar.gpu import read_gpu_info

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def create_agent_app(
    gpu_reader: Callable[..., Any] = read_gpu_info,
) -> FastAPI:
    app = FastAPI(
        title="Local LLM Radar GPU Agent",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'"
        return response

    @app.get("/gpu")
    def gpu() -> dict[str, Any]:
        # Sync route: FastAPI runs it in a worker thread, so a slow or missing
        # nvidia-smi does not block the agent's event loop.
        return gpu_reader().to_dict()

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "read_only": True}

    return app


app = create_agent_app()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Expose local NVIDIA GPU memory totals on loopback."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8766, help="Bind port (default: 8766)")
    parser.add_argument("--version", action="version", version=f"local-llm-radar-agent {__version__}")
    args = parser.parse_args(argv)

    if not (1 <= args.port <= 65535):
        parser.error("--port must be between 1 and 65535")
    if args.host not in LOOPBACK_HOSTS:
        print(
            "warning: GPU agent is binding beyond loopback. Use only on a trusted "
            "private network or behind operator-secured transport.",
            file=sys.stderr,
        )

    print(f"Local LLM Radar GPU agent on http://{args.host}:{args.port}/gpu")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
