"""Local GPU inspection helpers.

The optional agent exposes read-only totals from ``nvidia-smi``. There is no
telemetry upload, no remote command execution, and no vendor API key.
"""

from __future__ import annotations

import csv
import io
import subprocess
from collections.abc import Callable
from typing import Any

import httpx

from local_llm_radar.models import (
    GPUInfo,
    agent_gpu_url,
    clean_error,
    utc_iso,
)

NVIDIA_SMI_CMD = [
    "nvidia-smi",
    "--query-gpu=index,name,memory.total,memory.used,memory.free",
    "--format=csv,noheader,nounits",
]


class GPUParsingError(ValueError):
    pass


def _as_mb(value: str) -> int:
    try:
        number = float(value.strip())
    except (TypeError, ValueError) as exc:
        raise GPUParsingError("GPU memory value is not numeric") from exc
    if number < 0:
        raise GPUParsingError("GPU memory value is negative")
    return int(round(number))


def parse_nvidia_smi_output(output: str) -> list[dict[str, Any]]:
    """Parse the five-column CSV emitted by ``nvidia-smi``."""

    gpus: list[dict[str, Any]] = []
    reader = csv.reader(io.StringIO(output))
    for row in reader:
        if not row or all(not cell.strip() for cell in row):
            continue
        if len(row) != 5:
            raise GPUParsingError("unexpected nvidia-smi column count")
        index_text, name, total, used, free = (cell.strip() for cell in row)
        try:
            index = int(index_text)
        except ValueError as exc:
            raise GPUParsingError("GPU index is not an integer") from exc
        gpus.append(
            {
                "index": index,
                "name": name[:120] or f"GPU {index}",
                "total_memory_mb": _as_mb(total),
                "used_memory_mb": _as_mb(used),
                "free_memory_mb": _as_mb(free),
            }
        )
    return gpus


def _aggregate(gpus: list[dict[str, Any]]) -> GPUInfo:
    total = sum(int(gpu["total_memory_mb"]) for gpu in gpus)
    used = sum(int(gpu["used_memory_mb"]) for gpu in gpus)
    free = sum(int(gpu["free_memory_mb"]) for gpu in gpus)
    if total <= 0:
        return GPUInfo(available=False, error="GPU reported zero total memory")
    return GPUInfo(
        available=True,
        total_memory_mb=total,
        used_memory_mb=used,
        free_memory_mb=free,
        gpus=gpus,
        checked_at=utc_iso(),
    )


def read_gpu_info(
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    timeout: float = 3.0,
) -> GPUInfo:
    """Read GPU memory with ``nvidia-smi``; unknown when unavailable."""

    execute = runner or subprocess.run
    try:
        completed = execute(
            NVIDIA_SMI_CMD,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return GPUInfo(available=False, error="nvidia-smi is not installed or not on PATH")
    except subprocess.TimeoutExpired:
        return GPUInfo(available=False, error="nvidia-smi timed out")
    except OSError:
        return GPUInfo(available=False, error="nvidia-smi could not be executed")

    if completed.returncode != 0:
        return GPUInfo(
            available=False,
            error=f"nvidia-smi exited with status {completed.returncode}",
        )

    try:
        gpus = parse_nvidia_smi_output(completed.stdout or "")
    except GPUParsingError:
        return GPUInfo(available=False, error="nvidia-smi returned unexpected data")
    if not gpus:
        return GPUInfo(available=False, error="nvidia-smi reported no GPUs")
    return _aggregate(gpus)


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = int(value)
        return number if number >= 0 else None
    return None


async def fetch_gpu_info(
    client: httpx.AsyncClient,
    agent_url: str,
    secrets: set[str] | None = None,
) -> GPUInfo:
    """Fetch one configured local GPU agent. Failures are never fatal."""

    url = agent_gpu_url(agent_url)
    try:
        response = await client.get(url, follow_redirects=False)
    except httpx.TimeoutException:
        return GPUInfo(available=False, error="GPU agent request timed out")
    except httpx.TransportError:
        return GPUInfo(available=False, error="GPU agent is unreachable")
    except httpx.HTTPError:
        return GPUInfo(available=False, error="GPU agent request failed")

    if 300 <= response.status_code < 400:
        return GPUInfo(available=False, error="GPU agent redirected; redirect not followed")
    if response.status_code != 200:
        return GPUInfo(
            available=False,
            error=clean_error(f"GPU agent returned HTTP {response.status_code}", secrets),
        )
    try:
        payload = response.json()
    except ValueError:
        return GPUInfo(available=False, error="GPU agent returned malformed JSON")
    if not isinstance(payload, dict):
        return GPUInfo(available=False, error="GPU agent returned unexpected data")

    if payload.get("available") is not True:
        error = payload.get("error")
        if not isinstance(error, str) or not error.strip():
            error = "GPU agent reports GPU data unavailable"
        return GPUInfo(available=False, error=clean_error(error.strip()[:300], secrets))

    total = _int_or_none(payload.get("total_memory_mb"))
    used = _int_or_none(payload.get("used_memory_mb"))
    free = _int_or_none(payload.get("free_memory_mb"))
    gpus_raw = payload.get("gpus")
    gpus: list[dict[str, Any]] = []

    if isinstance(gpus_raw, list):
        for item in gpus_raw[:32]:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            gpus.append(
                {
                    "index": _int_or_none(item.get("index")),
                    "name": name[:120] if isinstance(name, str) else "GPU",
                    "total_memory_mb": _int_or_none(item.get("total_memory_mb")),
                    "used_memory_mb": _int_or_none(item.get("used_memory_mb")),
                    "free_memory_mb": _int_or_none(item.get("free_memory_mb")),
                }
            )

    if total is None or used is None:
        return GPUInfo(available=False, error="GPU agent returned incomplete memory data")
    if total <= 0 or used > total:
        return GPUInfo(available=False, error="GPU agent returned inconsistent memory data")
    if free is None:
        free = total - used
    free = max(0, min(free, total))

    checked_at = payload.get("checked_at")
    if not isinstance(checked_at, str) or len(checked_at) > 40:
        checked_at = utc_iso()

    return GPUInfo(
        available=True,
        total_memory_mb=total,
        used_memory_mb=used,
        free_memory_mb=free,
        gpus=gpus,
        checked_at=checked_at,
        source="agent",
    )
