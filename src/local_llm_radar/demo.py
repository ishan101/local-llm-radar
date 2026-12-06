"""Deterministic demo data.

Demo mode never contacts a network endpoint. Every value here is simulated and
is labeled as DEMO in both the HTML UI and the JSON API.
"""

from __future__ import annotations

from datetime import datetime

from local_llm_radar.models import (
    GPUInfo,
    ModelRecord,
    NodeSnapshot,
    utc_iso,
    utc_iso_offset,
)


def _model(
    name: str,
    size_bytes: int | None = None,
    parameter_size: str | None = None,
    quantization: str | None = None,
) -> ModelRecord:
    return ModelRecord(
        name=name,
        size_bytes=size_bytes,
        parameter_size=parameter_size,
        quantization=quantization,
    )


def _auth() -> dict[str, object]:
    return {"mode": "none", "env_var": None, "configured": False}


def demo_snapshots(now: datetime | None = None) -> list[NodeSnapshot]:
    """Return fixed demo snapshots; only timestamp labels move."""

    now_iso = utc_iso(now)
    llama = _model("llama3.1:8b", 4_920_000_000, "8.0B", "Q4_K_M")
    qwen = _model("qwen2.5-coder:7b", 4_680_000_000, "7.6B", "Q4_K_M")
    nomic = _model("nomic-embed-text:latest", 274_000_000, "137M", "F16")
    mistral = _model("mistral:7b", 4_370_000_000, "7.2B", "Q4_0")
    hermes = _model("hermes-3-8b", None, "8.0B", None)

    return [
        NodeSnapshot(
            name="demo-ollama-a",
            base_url="http://127.0.0.1:11434",
            protocol="ollama",
            status="online",
            latency_ms=18.4,
            checked_at=now_iso,
            last_success_at=now_iso,
            models=[llama, nomic, qwen],
            loaded_models=[llama, qwen],
            loaded_supported=True,
            gpu=GPUInfo(
                available=True,
                total_memory_mb=24_576,
                used_memory_mb=9_216,
                free_memory_mb=15_360,
                gpus=[
                    {
                        "index": 0,
                        "name": "Demo GPU A",
                        "total_memory_mb": 24_576,
                        "used_memory_mb": 9_216,
                        "free_memory_mb": 15_360,
                    }
                ],
                checked_at=now_iso,
                source="demo",
            ),
            auth=_auth(),
        ),
        NodeSnapshot(
            name="demo-ollama-b",
            base_url="http://127.0.0.1:11435",
            protocol="ollama",
            status="online",
            latency_ms=41.2,
            checked_at=now_iso,
            last_success_at=now_iso,
            models=[llama, mistral],
            loaded_models=[llama],
            loaded_supported=True,
            gpu=GPUInfo(
                available=True,
                total_memory_mb=16_384,
                used_memory_mb=6_144,
                free_memory_mb=10_240,
                gpus=[
                    {
                        "index": 0,
                        "name": "Demo GPU B",
                        "total_memory_mb": 16_384,
                        "used_memory_mb": 6_144,
                        "free_memory_mb": 10_240,
                    }
                ],
                checked_at=now_iso,
                source="demo",
            ),
            auth=_auth(),
        ),
        NodeSnapshot(
            name="demo-openai-vllm",
            base_url="http://127.0.0.1:8000/v1",
            protocol="openai-compatible",
            status="online",
            latency_ms=8.7,
            checked_at=now_iso,
            last_success_at=now_iso,
            models=[hermes, llama],
            loaded_models=None,
            loaded_supported=False,
            gpu=None,
            auth=_auth(),
            notices=["Loaded status is not available from the OpenAI-compatible API."],
        ),
        NodeSnapshot(
            name="demo-offline",
            base_url="http://127.0.0.1:11436",
            protocol="ollama",
            status="offline",
            error="connection refused (simulated)",
            checked_at=now_iso,
            last_success_at=utc_iso_offset(-1_200, now),
            auth=_auth(),
        ),
        NodeSnapshot(
            name="demo-unauthorized",
            base_url="http://127.0.0.1:8001/v1",
            protocol="openai-compatible",
            status="unauthorized",
            error="HTTP 401 authentication required (simulated)",
            latency_ms=12.1,
            checked_at=now_iso,
            last_success_at=None,
            auth=_auth(),
        ),
        NodeSnapshot(
            name="demo-unsupported",
            base_url="http://127.0.0.1:8080/v1",
            protocol="openai-compatible",
            status="unsupported",
            error="endpoint not supported (HTTP 404, simulated)",
            latency_ms=6.3,
            checked_at=now_iso,
            last_success_at=utc_iso_offset(-300, now),
            auth=_auth(),
        ),
    ]
