from __future__ import annotations

import json

import httpx
import pytest

from local_llm_radar.app import create_app


def make_settings():
    return {
        "refresh_interval_seconds": 15,
        "request_timeout_seconds": 2.5,
        "nodes": [
            {
                "name": "ollama-a",
                "base_url": "http://127.0.0.1:11434",
                "type": "ollama",
                "agent_url": "http://127.0.0.1:8766",
            },
            {
                "name": "vllm-b",
                "base_url": "http://127.0.0.1:8000/v1",
                "type": "openai-compatible",
            },
        ],
    }


def make_handler():
    async def handler(request):
        path = request.url.path
        if path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "llama3.1:8b", "size": 4_920_000_000},
                        {"name": "qwen2.5-coder:7b", "size": 4_680_000_000},
                    ]
                },
                request=request,
            )
        if path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "llama3.1:8b"}]}, request=request)
        if path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "hermes-3-8b"}]}, request=request)
        if path == "/gpu":
            return httpx.Response(
                200,
                json={
                    "available": True,
                    "total_memory_mb": 24576,
                    "used_memory_mb": 4096,
                    "free_memory_mb": 20480,
                    "gpus": [],
                    "checked_at": "2026-01-01T00:00:00Z",
                },
                request=request,
            )
        return httpx.Response(404, request=request)

    return handler


@pytest.mark.asyncio
async def test_dashboard_api_shape_and_values():
    from local_llm_radar.config import Settings

    app = create_app(Settings.model_validate(make_settings()), transport=httpx.MockTransport(make_handler()))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/api/dashboard")

    assert response.status_code == 200
    data = response.json()
    assert set(data) == {
        "generated_at",
        "demo",
        "version",
        "read_only",
        "refresh_interval_seconds",
        "request_timeout_seconds",
        "latency_note",
        "summary",
        "models",
        "nodes",
    }
    assert data["demo"] is False
    assert data["read_only"] is True
    assert data["refresh_interval_seconds"] == 15
    assert data["request_timeout_seconds"] == 2.5
    assert data["summary"] == {
        "total": 2,
        "online": 2,
        "offline": 0,
        "unauthorized": 0,
        "unsupported": 0,
        "models": 3,
        "loaded_models": 1,
        "gpu_nodes": 1,
    }
    assert data["latency_note"].startswith("latency_ms is")

    node_names = [node["name"] for node in data["nodes"]]
    assert node_names == ["ollama-a", "vllm-b"]
    assert set(data["nodes"][0]) == {
        "name",
        "base_url",
        "type",
        "status",
        "error",
        "latency_ms",
        "checked_at",
        "last_success_at",
        "models",
        "loaded_models",
        "loaded_supported",
        "gpu",
        "auth",
        "notices",
    }
    ollama, vllm = data["nodes"]
    assert ollama["status"] == "online"
    assert isinstance(ollama["latency_ms"], float)
    assert ollama["last_success_at"].endswith("Z")
    assert ollama["gpu"]["available"] is True
    assert ollama["gpu"]["free_memory_mb"] == 20480
    assert vllm["loaded_models"] is None
    assert vllm["loaded_supported"] is False
    assert any(model["name"] == "llama3.1:8b" for model in data["models"])


@pytest.mark.asyncio
async def test_suggestions_endpoint_ranking_and_validation():
    from local_llm_radar.config import Settings

    app = create_app(Settings.model_validate(make_settings()), transport=httpx.MockTransport(make_handler()))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        await client.get("/api/dashboard")
        response = await client.get("/api/suggestions", params={"model": "llama3.1:8b"})
        missing = await client.get("/api/suggestions")

    assert response.status_code == 200
    data = response.json()
    assert data["demo"] is False
    assert data["selected_model"] == "llama3.1:8b"
    assert data["disclaimer"] == "Not a capacity guarantee."
    assert [candidate["name"] for candidate in data["candidates"]] == ["ollama-a"]
    assert data["candidates"][0]["free_vram_mb"] == 20480
    assert missing.status_code == 422


@pytest.mark.asyncio
async def test_html_and_static_assets_are_local():
    from local_llm_radar.config import Settings

    app = create_app(Settings.model_validate(make_settings()), transport=httpx.MockTransport(make_handler()))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        index = await client.get("/")
        script = await client.get("/static/app.js")
        styles = await client.get("/static/styles.css")

    assert index.status_code == 200
    assert index.headers["content-type"].startswith("text/html")
    assert "Local LLM Radar" in index.text
    assert "/static/app.js" in index.text
    assert "https://" not in index.text
    assert "http://" not in index.text
    assert script.status_code == 200
    assert "fetch(" in script.text
    assert styles.status_code == 200
    assert "--accent" in styles.text


@pytest.mark.asyncio
async def test_security_headers_and_read_only_methods():
    from local_llm_radar.config import Settings

    app = create_app(Settings.model_validate(make_settings()), transport=httpx.MockTransport(make_handler()))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/api/health")
        posted = await client.post("/api/dashboard", json={"base_url": "http://evil"})

    assert response.json()["status"] == "ok"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"
    assert posted.status_code == 405


@pytest.mark.asyncio
async def test_tokens_never_appear_in_dashboard_output(monkeypatch):
    from local_llm_radar.config import Settings

    secret = "api-output-super-secret"
    monkeypatch.setenv("API_NODE_TOKEN", secret)

    async def handler(request):
        assert request.headers["authorization"] == f"Bearer {secret}"
        return httpx.Response(401, json={"error": "bad token"}, request=request)

    settings = Settings.model_validate(
        {
            "nodes": [
                {
                    "name": "secured",
                    "base_url": "http://127.0.0.1:11434",
                    "type": "ollama",
                    "token_env": "API_NODE_TOKEN",
                }
            ]
        }
    )
    app = create_app(settings, transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/api/dashboard")

    body = json.dumps(response.json())
    assert secret not in body
    node = response.json()["nodes"][0]
    assert node["status"] == "unauthorized"
    assert node["auth"] == {
        "mode": "bearer_env",
        "env_var": "API_NODE_TOKEN",
        "configured": True,
    }


@pytest.mark.asyncio
async def test_demo_api_is_labeled_and_deterministic():
    app = create_app(None, demo=True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/api/dashboard")
        suggestion = await client.get(
            "/api/suggestions", params={"model": "llama3.1:8b"}
        )

    data = response.json()
    assert data["demo"] is True
    assert data["summary"] == {
        "total": 6,
        "online": 3,
        "offline": 1,
        "unauthorized": 1,
        "unsupported": 1,
        "models": 5,
        "loaded_models": 2,
        "gpu_nodes": 2,
    }
    assert [node["name"] for node in data["nodes"]] == [
        "demo-ollama-a",
        "demo-ollama-b",
        "demo-openai-vllm",
        "demo-offline",
        "demo-unauthorized",
        "demo-unsupported",
    ]
    ranking = suggestion.json()
    assert ranking["demo"] is True
    assert [item["name"] for item in ranking["candidates"]] == [
        "demo-ollama-a",
        "demo-ollama-b",
        "demo-openai-vllm",
    ]
    assert ranking["disclaimer"] == "Not a capacity guarantee."


@pytest.mark.asyncio
async def test_demo_does_not_use_network_transport():
    async def exploding_handler(request):
        raise AssertionError("demo mode must not make network requests")

    app = create_app(None, demo=True, transport=httpx.MockTransport(exploding_handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        dashboard = await client.get("/api/dashboard")
        suggestions = await client.get("/api/suggestions", params={"model": "mistral:7b"})

    assert dashboard.status_code == 200
    assert suggestions.status_code == 200
