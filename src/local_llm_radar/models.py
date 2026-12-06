"""Shared data structures, timestamps, redaction, and endpoint URL helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

REDACTED = "[REDACTED]"
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(moment: datetime | None = None) -> str:
    value = moment or utc_now()
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def utc_iso_offset(seconds: int, now: datetime | None = None) -> str:
    return utc_iso((now or utc_now()) + timedelta(seconds=seconds))


def redact(text: str, secrets: set[str] | None = None) -> str:
    """Remove configured token values and bearer-looking fragments from text."""

    cleaned = str(text)
    for secret in sorted(secrets or set(), key=len, reverse=True):
        if secret:
            cleaned = cleaned.replace(secret, REDACTED)
    cleaned = _BEARER_RE.sub(r"\1" + REDACTED, cleaned)
    return cleaned[:400]


def clean_error(message: str, secrets: set[str] | None = None) -> str:
    return redact(message, secrets)


@dataclass
class ModelRecord:
    name: str
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "size_bytes": self.size_bytes,
            "parameter_size": self.parameter_size,
            "quantization": self.quantization,
        }


@dataclass
class GPUInfo:
    available: bool = False
    total_memory_mb: int | None = None
    used_memory_mb: int | None = None
    free_memory_mb: int | None = None
    gpus: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    checked_at: str | None = None
    source: str = "nvidia-smi"

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "total_memory_mb": self.total_memory_mb,
            "used_memory_mb": self.used_memory_mb,
            "free_memory_mb": self.free_memory_mb,
            "gpus": self.gpus,
            "error": self.error,
            "checked_at": self.checked_at,
            "source": self.source,
        }


@dataclass
class NodeSnapshot:
    name: str
    base_url: str
    protocol: str
    status: str
    error: str | None = None
    latency_ms: float | None = None
    checked_at: str = field(default_factory=utc_iso)
    last_success_at: str | None = None
    models: list[ModelRecord] = field(default_factory=list)
    loaded_models: list[ModelRecord] | None = None
    loaded_supported: bool = False
    gpu: GPUInfo | None = None
    auth: dict[str, Any] = field(default_factory=dict)
    notices: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "base_url": self.base_url,
            "type": self.protocol,
            "status": self.status,
            "error": self.error,
            "latency_ms": self.latency_ms,
            "checked_at": self.checked_at,
            "last_success_at": self.last_success_at,
            "models": [model.to_dict() for model in self.models],
            "loaded_models": (
                None
                if self.loaded_models is None
                else [model.to_dict() for model in self.loaded_models]
            ),
            "loaded_supported": self.loaded_supported,
            "gpu": self.gpu.to_dict() if self.gpu else None,
            "auth": self.auth,
            "notices": list(self.notices),
        }


def _base_parts(base_url: str) -> tuple[str, str, str]:
    parts = urlsplit(base_url)
    path = parts.path.rstrip("/")
    return parts.scheme, parts.netloc, path


def ollama_endpoint(base_url: str, suffix: str) -> str:
    """Build /api/tags or /api/ps without duplicating an existing API prefix."""

    if suffix not in {"tags", "ps"}:
        raise ValueError("unsupported Ollama endpoint")
    scheme, netloc, path = _base_parts(base_url)
    for terminal in ("/api/tags", "/api/ps"):
        if path.endswith(terminal):
            path = path[: -len(terminal)]
            break
    if not path.endswith("/api"):
        path = f"{path}/api"
    path = f"{path}/{suffix}"
    return urlunsplit((scheme, netloc, path, "", ""))


def openai_models_url(base_url: str) -> str:
    """Build a /models URL, tolerating bases that already end in /v1 or /models."""

    scheme, netloc, path = _base_parts(base_url)
    if path.endswith("/v1/models") or path.endswith("/models"):
        final_path = path
    elif path.endswith("/v1"):
        final_path = f"{path}/models"
    else:
        final_path = f"{path}/v1/models"
    return urlunsplit((scheme, netloc, final_path, "", ""))


def agent_gpu_url(agent_url: str) -> str:
    scheme, netloc, path = _base_parts(agent_url)
    if not path.endswith("/gpu"):
        path = f"{path}/gpu" if path else "/gpu"
    return urlunsplit((scheme, netloc, path, "", ""))
