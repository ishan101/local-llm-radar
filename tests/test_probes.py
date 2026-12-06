from __future__ import annotations

import json

import httpx
import pytest

from local_llm_radar.models import utc_iso
from local_llm_radar.probes import probe_node


def response(request, status=200, payload=None, content=None):
    if content is not None:
        return httpx.Response(status, content=content, request=request)
    return httpx.Response(status, json=payload, request=request)


@pytest.mark.asyncio
async def test_ollama_online_with_loaded_models(node_factory):
    calls = []

    async def handler(request):
        calls.append(request)
        if request.url.path == "/api/tags":
            return response(
                request,
                payload={
                    "models": [
                        {
                            "name": "llama3.1:8b",
                            "size": 4_920_000_000,
                            "details": {
                                "parameter_size": "8.0B",
                                "quantization_level": "Q4_K_M",
                            },
                        },
                        {
                            "name": "nomic-embed-text:latest",
                            "size": 274_000_000,
                            "details": {"parameter_size": "137M"},
                        },
                    ]
                },
            )
        if request.url.path == "/api/ps":
            return response(request, payload={"models": [{"name": "llama3.1:8b"}]})
        return response(request, status=404)

    node = node_factory(name="ollama-a")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert snapshot.status == "online"
    assert [model.name for model in snapshot.models] == [
        "llama3.1:8b",
        "nomic-embed-text:latest",
    ]
    assert snapshot.models[0].size_bytes == 4_920_000_000
    assert snapshot.models[0].parameter_size == "8.0B"
    assert snapshot.models[0].quantization == "Q4_K_M"
    assert snapshot.loaded_supported is True
    assert [model.name for model in snapshot.loaded_models] == ["llama3.1:8b"]
    assert snapshot.latency_ms is not None and snapshot.latency_ms >= 0
    assert snapshot.last_success_at == snapshot.checked_at
    assert snapshot.last_success_at.endswith("Z")
    assert [call.url.path for call in calls] == ["/api/tags", "/api/ps"]


@pytest.mark.asyncio
async def test_openai_compatible_normalizes_base_and_is_availability_only(node_factory):
    seen = []

    async def handler(request):
        seen.append(request.url.path)
        return response(request, payload={"object": "list", "data": [{"id": "hermes-3-8b"}]})

    node = node_factory(
        name="vllm", base_url="http://127.0.0.1:8000/v1", type="openai-compatible"
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert seen == ["/v1/models"]
    assert snapshot.status == "online"
    assert [model.name for model in snapshot.models] == ["hermes-3-8b"]
    assert snapshot.loaded_models is None
    assert snapshot.loaded_supported is False


@pytest.mark.asyncio
async def test_openai_base_without_v1_adds_v1(node_factory):
    seen = []

    async def handler(request):
        seen.append(request.url.path)
        return response(request, payload={"data": []})

    node = node_factory(
        name="vllm", base_url="http://127.0.0.1:9000", type="openai-compatible"
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert seen == ["/v1/models"]
    assert snapshot.status == "online"
    assert snapshot.models == []


@pytest.mark.asyncio
async def test_offline_connection_error_is_isolated(node_factory):
    async def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    node = node_factory()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert snapshot.status == "offline"
    assert "connection failed" in snapshot.error
    assert snapshot.latency_ms is None
    assert snapshot.last_success_at is None


@pytest.mark.asyncio
async def test_timeout_returns_offline(node_factory):
    async def handler(request):
        raise httpx.ReadTimeout("timed out", request=request)

    node = node_factory()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert snapshot.status == "offline"
    assert snapshot.error == "request timed out"


@pytest.mark.asyncio
async def test_malformed_json_is_unsupported(node_factory):
    async def handler(request):
        return response(request, content=b"{not-json")

    node = node_factory()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert snapshot.status == "unsupported"
    assert "malformed JSON" in snapshot.error


@pytest.mark.asyncio
async def test_unexpected_response_shape_is_unsupported(node_factory):
    async def handler(request):
        return response(request, payload={"not_models": []})

    node = node_factory()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert snapshot.status == "unsupported"
    assert "response shape" in snapshot.error


@pytest.mark.asyncio
async def test_auth_401_is_unauthorized_and_token_is_redacted(node_factory, monkeypatch):
    secret = "super-secret-token-value"
    monkeypatch.setenv("TEST_NODE_TOKEN", secret)
    seen_auth = []

    async def handler(request):
        seen_auth.append(request.headers.get("authorization"))
        return response(request, status=401, payload={"error": "no"})

    node = node_factory(token_env="TEST_NODE_TOKEN")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node, secrets={secret})

    assert seen_auth == [f"Bearer {secret}"]
    assert snapshot.status == "unauthorized"
    assert "401" in snapshot.error
    serialized = json.dumps(snapshot.to_dict())
    assert secret not in serialized
    assert snapshot.auth == {
        "mode": "bearer_env",
        "env_var": "TEST_NODE_TOKEN",
        "configured": True,
    }


@pytest.mark.asyncio
async def test_missing_token_env_is_unauthorized_without_request(node_factory, monkeypatch):
    monkeypatch.delenv("MISSING_NODE_TOKEN", raising=False)
    called = []

    async def handler(request):
        called.append(request)
        return response(request, payload={"models": []})

    node = node_factory(token_env="MISSING_NODE_TOKEN")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert called == []
    assert snapshot.status == "unauthorized"
    assert "MISSING_NODE_TOKEN" in snapshot.error


@pytest.mark.asyncio
async def test_connection_error_redacts_configured_token(node_factory, monkeypatch):
    secret = "leaky-connection-secret"
    monkeypatch.setenv("LEAK_TOKEN", secret)

    async def handler(request):
        raise httpx.ConnectError(f"failure involving {secret}", request=request)

    node = node_factory(token_env="LEAK_TOKEN")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node, secrets={secret})

    assert secret not in json.dumps(snapshot.to_dict())
    assert "[REDACTED]" in snapshot.error


@pytest.mark.asyncio
async def test_redirect_is_not_followed(node_factory):
    calls = []

    async def handler(request):
        calls.append(request)
        return httpx.Response(
            302,
            headers={"location": "http://evil.example/steal"},
            request=request,
        )

    node = node_factory()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=False
    ) as client:
        snapshot = await probe_node(client, node)

    assert len(calls) == 1
    assert snapshot.status == "unsupported"
    assert "redirect" in snapshot.error.lower()


@pytest.mark.asyncio
async def test_ollama_ps_unsupported_still_online(node_factory):
    async def handler(request):
        if request.url.path == "/api/tags":
            return response(request, payload={"models": [{"name": "qwen2.5:7b"}]})
        return response(request, status=404, payload={"error": "not found"})

    node = node_factory()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert snapshot.status == "online"
    assert snapshot.loaded_supported is False
    assert snapshot.loaded_models is None
    assert any("not supported" in notice.lower() for notice in snapshot.notices)


@pytest.mark.asyncio
async def test_unknown_endpoint_404_is_unsupported(node_factory):
    async def handler(request):
        return response(request, status=404, payload={"detail": "nope"})

    node = node_factory()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        snapshot = await probe_node(client, node)

    assert snapshot.status == "unsupported"
    assert "404" in snapshot.error


def test_utc_iso_is_zulu():
    assert utc_iso().endswith("Z")
