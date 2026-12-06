"""Read-only probes for Ollama and OpenAI-compatible model servers."""

from __future__ import annotations

import time
from typing import Any

import httpx

from local_llm_radar.config import NodeConfig, public_node_auth, token_for
from local_llm_radar.models import (
    ModelRecord,
    NodeSnapshot,
    clean_error,
    ollama_endpoint,
    openai_models_url,
    utc_iso,
)


class MalformedPayload(ValueError):
    pass


def _truncate_name(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    name = value.strip()
    if not name:
        return None
    return name[:300]


def _safe_size(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = int(value)
        return number if number >= 0 else None
    return None


def parse_ollama_models(payload: Any) -> list[ModelRecord]:
    """Parse an Ollama /api/tags or /api/ps response."""

    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        raise MalformedPayload("expected an object with a models array")

    records: list[ModelRecord] = []
    seen: set[str] = set()
    for item in payload["models"][:2000]:
        if not isinstance(item, dict):
            continue
        name = _truncate_name(item.get("name")) or _truncate_name(item.get("model"))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        details = item.get("details")
        details = details if isinstance(details, dict) else {}
        parameter_size = details.get("parameter_size")
        quantization = details.get("quantization_level")
        records.append(
            ModelRecord(
                name=name,
                size_bytes=_safe_size(item.get("size")),
                parameter_size=parameter_size if isinstance(parameter_size, str) else None,
                quantization=quantization if isinstance(quantization, str) else None,
            )
        )
    records.sort(key=lambda model: model.name.casefold())
    return records


def parse_openai_models(payload: Any) -> list[ModelRecord]:
    """Parse an OpenAI-compatible /v1/models response (availability only)."""

    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise MalformedPayload("expected an object with a data array")

    records: list[ModelRecord] = []
    seen: set[str] = set()
    for item in payload["data"][:2000]:
        if not isinstance(item, dict):
            continue
        name = _truncate_name(item.get("id"))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        records.append(ModelRecord(name=name))
    records.sort(key=lambda model: model.name.casefold())
    return records


def _status_for_http(status_code: int) -> tuple[str, str]:
    if status_code in {401, 403}:
        return "unauthorized", f"HTTP {status_code} authentication required"
    if 300 <= status_code < 400:
        return "unsupported", f"HTTP {status_code} redirect not followed"
    if status_code in {404, 405, 501}:
        return "unsupported", f"endpoint not supported (HTTP {status_code})"
    return "offline", f"HTTP {status_code}"


def _base_snapshot(node: NodeConfig, *, checked_at: str) -> NodeSnapshot:
    return NodeSnapshot(
        name=node.name,
        base_url=node.base_url,
        protocol=node.type,
        status="offline",
        checked_at=checked_at,
        auth=public_node_auth(node),
    )


def _snapshot_from_failure(
    node: NodeConfig,
    status: str,
    error: str,
    *,
    checked_at: str,
    secrets: set[str] | None,
) -> NodeSnapshot:
    snapshot = _base_snapshot(node, checked_at=checked_at)
    snapshot.status = status
    snapshot.error = clean_error(error, secrets)
    return snapshot


async def _probe_ollama_loaded(
    client: httpx.AsyncClient,
    node: NodeConfig,
    headers: dict[str, str],
    snapshot: NodeSnapshot,
    secrets: set[str] | None,
) -> None:
    url = ollama_endpoint(node.base_url, "ps")
    try:
        response = await client.get(url, headers=headers, follow_redirects=False)
    except httpx.TimeoutException:
        snapshot.notices.append("Running-model request timed out; loaded status unknown.")
        return
    except httpx.TransportError:
        snapshot.notices.append("Running-model endpoint unreachable; loaded status unknown.")
        return
    except httpx.HTTPError:
        snapshot.notices.append("Running-model request failed; loaded status unknown.")
        return

    if response.status_code == 200:
        try:
            snapshot.loaded_models = parse_ollama_models(response.json())
            snapshot.loaded_supported = True
        except ValueError:
            snapshot.notices.append("Running-model endpoint returned malformed data.")
        return
    if response.status_code in {401, 403}:
        snapshot.notices.append("Running-model endpoint requires authorization.")
    elif 300 <= response.status_code < 400:
        snapshot.notices.append("Running-model redirect was not followed.")
    elif response.status_code in {404, 405, 501}:
        snapshot.notices.append("Running-model endpoint is not supported by this server.")
    else:
        snapshot.notices.append(
            clean_error(f"Running-model endpoint returned HTTP {response.status_code}.", secrets)
        )


async def probe_node(
    client: httpx.AsyncClient,
    node: NodeConfig,
    secrets: set[str] | None = None,
) -> NodeSnapshot:
    """Probe one node. No redirects, no retries, no request bodies."""

    checked_at = utc_iso()
    token = token_for(node)
    if node.token_env and token is None:
        return _snapshot_from_failure(
            node,
            "unauthorized",
            f"environment variable {node.token_env} is not set",
            checked_at=checked_at,
            secrets=secrets,
        )

    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    url = (
        ollama_endpoint(node.base_url, "tags")
        if node.type == "ollama"
        else openai_models_url(node.base_url)
    )

    started = time.perf_counter()
    try:
        response = await client.get(url, headers=headers, follow_redirects=False)
    except httpx.TimeoutException:
        return _snapshot_from_failure(
            node,
            "offline",
            "request timed out",
            checked_at=checked_at,
            secrets=secrets,
        )
    except httpx.TransportError as exc:
        return _snapshot_from_failure(
            node,
            "offline",
            f"connection failed: {exc}",
            checked_at=checked_at,
            secrets=secrets,
        )
    except httpx.HTTPError as exc:
        return _snapshot_from_failure(
            node,
            "offline",
            f"request failed: {exc}",
            checked_at=checked_at,
            secrets=secrets,
        )
    latency_ms = round((time.perf_counter() - started) * 1000, 1)

    if response.status_code != 200:
        status, error = _status_for_http(response.status_code)
        snapshot = _snapshot_from_failure(
            node,
            status,
            error,
            checked_at=checked_at,
            secrets=secrets,
        )
        snapshot.latency_ms = latency_ms
        return snapshot

    try:
        payload = response.json()
    except ValueError:
        return _snapshot_from_failure(
            node,
            "unsupported",
            "malformed JSON from models endpoint",
            checked_at=checked_at,
            secrets=secrets,
        )

    try:
        models = (
            parse_ollama_models(payload)
            if node.type == "ollama"
            else parse_openai_models(payload)
        )
    except MalformedPayload:
        return _snapshot_from_failure(
            node,
            "unsupported",
            "unexpected response shape from models endpoint",
            checked_at=checked_at,
            secrets=secrets,
        )

    snapshot = _base_snapshot(node, checked_at=checked_at)
    snapshot.status = "online"
    snapshot.latency_ms = latency_ms
    snapshot.last_success_at = checked_at
    snapshot.models = models

    if node.type == "ollama":
        await _probe_ollama_loaded(client, node, headers, snapshot, secrets)
    else:
        # The OpenAI-compatible API exposes availability only. A model being
        # listed does not prove it is resident in memory.
        snapshot.loaded_models = None
        snapshot.loaded_supported = False

    return snapshot
