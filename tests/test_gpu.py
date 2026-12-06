from __future__ import annotations

import subprocess

import httpx
import pytest

from local_llm_radar.agent import create_agent_app
from local_llm_radar.gpu import (
    NVIDIA_SMI_CMD,
    fetch_gpu_info,
    parse_nvidia_smi_output,
    read_gpu_info,
)
from local_llm_radar.models import GPUInfo


def test_parse_nvidia_smi_output():
    output = (
        "0, NVIDIA GeForce RTX 4090, 24576, 1024, 23552\n"
        "1, NVIDIA GeForce RTX 3060, 12288, 2048, 10240\n"
    )
    gpus = parse_nvidia_smi_output(output)
    assert len(gpus) == 2
    assert gpus[1]["name"] == "NVIDIA GeForce RTX 3060"
    assert gpus[1]["free_memory_mb"] == 10240


def test_parse_nvidia_smi_output_rejects_bad_rows():
    with pytest.raises(ValueError):
        parse_nvidia_smi_output("0, GPU, 100\n")
    with pytest.raises(ValueError):
        parse_nvidia_smi_output("0, GPU, N/A, 10, 10\n")


def test_read_gpu_info_aggregates(monkeypatch):
    completed = subprocess.CompletedProcess(
        NVIDIA_SMI_CMD,
        0,
        stdout=(
            "0, GPU A, 24576, 1024, 23552\n"
            "1, GPU B, 12288, 2048, 10240\n"
        ),
        stderr="",
    )
    info = read_gpu_info(runner=lambda *args, **kwargs: completed)
    assert info.available is True
    assert info.total_memory_mb == 36864
    assert info.used_memory_mb == 3072
    assert info.free_memory_mb == 33792
    assert len(info.gpus) == 2
    assert info.checked_at.endswith("Z")


def test_read_gpu_info_missing_binary_is_unknown():
    def unavailable(*args, **kwargs):
        raise FileNotFoundError

    info = read_gpu_info(runner=unavailable)
    assert info.available is False
    assert "not installed" in info.error


def test_read_gpu_info_nonzero_exit_is_unknown():
    completed = subprocess.CompletedProcess(NVIDIA_SMI_CMD, 9, stdout="", stderr="boom")
    info = read_gpu_info(runner=lambda *args, **kwargs: completed)
    assert info.available is False
    assert "status 9" in info.error


def test_read_gpu_info_no_gpus_is_unknown():
    completed = subprocess.CompletedProcess(NVIDIA_SMI_CMD, 0, stdout="", stderr="")
    info = read_gpu_info(runner=lambda *args, **kwargs: completed)
    assert info.available is False
    assert "no GPUs" in info.error


@pytest.mark.asyncio
async def test_fetch_gpu_info_success():
    payload = {
        "available": True,
        "total_memory_mb": 24576,
        "used_memory_mb": 8192,
        "free_memory_mb": 16384,
        "gpus": [
            {
                "index": 0,
                "name": "GPU A",
                "total_memory_mb": 24576,
                "used_memory_mb": 8192,
                "free_memory_mb": 16384,
            }
        ],
        "checked_at": "2026-01-01T00:00:00Z",
    }

    async def handler(request):
        assert request.url.path == "/gpu"
        return httpx.Response(200, json=payload, request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        info = await fetch_gpu_info(client, "http://127.0.0.1:8766")

    assert info.available is True
    assert info.free_memory_mb == 16384
    assert info.source == "agent"
    assert info.checked_at == "2026-01-01T00:00:00Z"


@pytest.mark.asyncio
async def test_fetch_gpu_info_missing_fields_is_unknown():
    async def handler(request):
        return httpx.Response(
            200, json={"available": True, "used_memory_mb": 10}, request=request
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        info = await fetch_gpu_info(client, "http://127.0.0.1:8766")

    assert info.available is False
    assert "incomplete" in info.error


@pytest.mark.asyncio
async def test_fetch_gpu_info_reports_agent_unavailable():
    async def handler(request):
        return httpx.Response(
            200,
            json={"available": False, "error": "nvidia-smi unavailable"},
            request=request,
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        info = await fetch_gpu_info(client, "http://127.0.0.1:8766")

    assert info.available is False
    assert info.error == "nvidia-smi unavailable"


@pytest.mark.asyncio
async def test_fetch_gpu_info_does_not_follow_redirects():
    calls = []

    async def handler(request):
        calls.append(request)
        return httpx.Response(
            307,
            headers={"location": "http://evil.example/gpu"},
            request=request,
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=False
    ) as client:
        info = await fetch_gpu_info(client, "http://127.0.0.1:8766")

    assert len(calls) == 1
    assert info.available is False
    assert "redirect" in info.error.lower()


@pytest.mark.asyncio
async def test_fetch_gpu_info_timeout_is_unknown():
    async def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        info = await fetch_gpu_info(client, "http://127.0.0.1:8766")

    assert info.available is False
    assert "timed out" in info.error


@pytest.mark.asyncio
async def test_agent_endpoint_returns_totals_and_unknown():
    fake = GPUInfo(
        available=True,
        total_memory_mb=12288,
        used_memory_mb=2048,
        free_memory_mb=10240,
        gpus=[],
        checked_at="2026-01-01T00:00:00Z",
    )
    app = create_agent_app(lambda: fake)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent"
    ) as client:
        payload = (await client.get("/gpu")).json()
        health = (await client.get("/health")).json()

    assert payload["available"] is True
    assert payload["free_memory_mb"] == 10240
    assert health["status"] == "ok"

    unknown_app = create_agent_app(lambda: GPUInfo(available=False, error="no GPU"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=unknown_app), base_url="http://agent"
    ) as client:
        unknown = (await client.get("/gpu")).json()

    assert unknown["available"] is False
    assert unknown["error"] == "no GPU"
