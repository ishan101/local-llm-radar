from __future__ import annotations

import asyncio

import httpx
import pytest

from local_llm_radar.radar import Radar


@pytest.mark.asyncio
async def test_nodes_are_probed_concurrently(settings_factory):
    started = 0
    both_started = asyncio.Event()

    async def handler(request):
        nonlocal started
        started += 1
        if started >= 2:
            both_started.set()
        try:
            await asyncio.wait_for(both_started.wait(), timeout=2)
        except TimeoutError:
            return httpx.Response(500, json={"error": "sequential"}, request=request)
        return httpx.Response(200, json={"data": [{"id": "shared"}]}, request=request)

    settings = settings_factory(
        nodes=[
            {"name": "a", "base_url": "http://a.local:8000/v1", "type": "openai-compatible"},
            {"name": "b", "base_url": "http://b.local:8000/v1", "type": "openai-compatible"},
        ]
    )
    radar = Radar(settings, transport=httpx.MockTransport(handler))
    snapshots = await radar.snapshots(force=True)

    assert started == 2
    assert [snapshot.status for snapshot in snapshots] == ["online", "online"]


@pytest.mark.asyncio
async def test_one_node_failure_does_not_hide_others(settings_factory):
    async def handler(request):
        if "bad" in request.url.host:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json={"data": [{"id": "good-model"}]}, request=request)

    settings = settings_factory(
        nodes=[
            {"name": "bad", "base_url": "http://bad.local:8000/v1", "type": "openai-compatible"},
            {"name": "good", "base_url": "http://good.local:8000/v1", "type": "openai-compatible"},
        ]
    )
    radar = Radar(settings, transport=httpx.MockTransport(handler))
    snapshots = await radar.snapshots(force=True)
    by_name = {snapshot.name: snapshot for snapshot in snapshots}

    assert by_name["bad"].status == "offline"
    assert by_name["good"].status == "online"
    assert [model.name for model in by_name["good"].models] == ["good-model"]


@pytest.mark.asyncio
async def test_last_success_is_retained_after_failure(settings_factory):
    state = {"online": True}

    async def handler(request):
        if state["online"]:
            return httpx.Response(200, json={"data": [{"id": "model"}]}, request=request)
        raise httpx.ConnectError("refused", request=request)

    settings = settings_factory(
        nodes=[
            {
                "name": "flaky",
                "base_url": "http://flaky.local:8000/v1",
                "type": "openai-compatible",
            }
        ]
    )
    radar = Radar(settings, transport=httpx.MockTransport(handler))
    first = (await radar.snapshots(force=True))[0]
    assert first.status == "online"
    assert first.last_success_at is not None

    # Pin an old timestamp so retention is distinguishable from a same-second
    # re-check that happened to succeed.
    old_timestamp = "2026-01-01T00:00:00Z"
    radar._by_name["flaky"].last_success_at = old_timestamp

    state["online"] = False
    second = (await radar.snapshots(force=True))[0]
    assert second.status == "offline"
    assert second.last_success_at == old_timestamp
    assert second.latency_ms is None


@pytest.mark.asyncio
async def test_gpu_agent_is_attached_to_node(settings_factory):
    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "llama"}]}, request=request)
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "llama"}]}, request=request)
        if request.url.path == "/gpu":
            return httpx.Response(
                200,
                json={
                    "available": True,
                    "total_memory_mb": 24576,
                    "used_memory_mb": 4096,
                    "free_memory_mb": 20480,
                    "gpus": [],
                },
                request=request,
            )
        return httpx.Response(404, request=request)

    settings = settings_factory(
        nodes=[
            {
                "name": "with-gpu",
                "base_url": "http://gpu.local:11434",
                "type": "ollama",
                "agent_url": "http://gpu.local:8766",
            }
        ]
    )
    radar = Radar(settings, transport=httpx.MockTransport(handler))
    snapshot = (await radar.snapshots(force=True))[0]

    assert snapshot.status == "online"
    assert snapshot.gpu is not None
    assert snapshot.gpu.available is True
    assert snapshot.gpu.free_memory_mb == 20480


@pytest.mark.asyncio
async def test_missing_gpu_agent_is_unknown_not_fatal(settings_factory):
    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []}, request=request)
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []}, request=request)
        raise httpx.ConnectError("agent down", request=request)

    settings = settings_factory(
        nodes=[
            {
                "name": "gpu-node",
                "base_url": "http://gpu.local:11434",
                "type": "ollama",
                "agent_url": "http://gpu.local:8766",
            }
        ]
    )
    radar = Radar(settings, transport=httpx.MockTransport(handler))
    snapshot = (await radar.snapshots(force=True))[0]

    assert snapshot.status == "online"
    assert snapshot.gpu is not None
    assert snapshot.gpu.available is False
    assert "unreachable" in snapshot.gpu.error
