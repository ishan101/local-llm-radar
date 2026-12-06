from __future__ import annotations

import socket
import threading
import time

import httpx
import uvicorn

from local_llm_radar.app import create_app


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_demo_server_over_http():
    port = free_loopback_port()
    app = create_app(None, demo=True)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="demo-uvicorn", daemon=True)
    thread.start()

    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)

    try:
        assert server.started, "demo server did not start on loopback"
        base = f"http://127.0.0.1:{port}"

        index = httpx.get(base + "/", timeout=5)
        assert index.status_code == 200
        assert index.headers["content-type"].startswith("text/html")
        assert "Local LLM Radar" in index.text
        assert "/static/app.js" in index.text

        dashboard = httpx.get(base + "/api/dashboard", timeout=5)
        assert dashboard.status_code == 200
        payload = dashboard.json()
        assert payload["demo"] is True
        assert payload["summary"]["total"] == 6
        assert payload["nodes"][0]["name"] == "demo-ollama-a"

        health = httpx.get(base + "/api/health", timeout=5)
        assert health.json() == {
            "status": "ok",
            "version": "0.1.0",
            "demo": True,
            "read_only": True,
        }
    finally:
        server.should_exit = True
        thread.join(timeout=10)

    assert not thread.is_alive()
