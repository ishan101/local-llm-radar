"""Command-line entry point."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import uvicorn

from local_llm_radar import __version__
from local_llm_radar.app import create_app
from local_llm_radar.config import ConfigError, load_config

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
DEFAULT_CONFIG_NAMES = ("config.yaml", "config.yml", "config.json")


def _discover_config() -> Path | None:
    for name in DEFAULT_CONFIG_NAMES:
        candidate = Path.cwd() / name
        if candidate.is_file():
            return candidate
    return None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="local-llm-radar",
        description=(
            "Read-only local dashboard for Ollama and OpenAI-compatible model "
            "servers. Binds to loopback by default."
        ),
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="Path to a local JSON or YAML config file.",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run with deterministic simulated data; no network probes.",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="Override bind host (default from config, otherwise 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Override bind port (default from config, otherwise 8765).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"local-llm-radar {__version__}",
    )
    args = parser.parse_args(argv)

    if args.demo and args.config:
        parser.error("--demo and --config cannot be used together")

    settings = None
    config_path = args.config
    if not args.demo:
        if config_path is None:
            config_path = _discover_config()
        if config_path is None:
            parser.error(
                "no config file supplied. Use --config PATH, or --demo for "
                "simulated data."
            )
        try:
            settings = load_config(config_path)
        except ConfigError as exc:
            parser.exit(2, f"configuration error: {exc}\n")

    host = args.host or (settings.bind_host if settings else "127.0.0.1")
    port = args.port if args.port is not None else (settings.bind_port if settings else 8765)
    if not (1 <= port <= 65535):
        parser.error("--port must be between 1 and 65535")

    if host not in LOOPBACK_HOSTS:
        print(
            "warning: binding beyond loopback. This dashboard has no built-in "
            "authentication; use a trusted network or operator-managed access "
            "control.",
            file=sys.stderr,
        )

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = create_app(settings, demo=args.demo)
    label = " [DEMO - simulated data]" if args.demo else ""
    print(f"Local LLM Radar {__version__} on http://{host}:{port}{label}")

    uvicorn.run(app, host=host, port=port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
