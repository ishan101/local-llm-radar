"""Transparent rule-based node suggestion.

The ranking is deliberately simple and explainable: only online nodes that
advertise the selected model are considered, then known free GPU memory
(descending) and health-request latency (ascending). It is not a benchmark and
not a capacity guarantee.
"""

from __future__ import annotations

from typing import Any

from local_llm_radar.models import NodeSnapshot, utc_iso

RULE = (
    "Only online nodes that advertise the selected model are considered. "
    "They are ordered by known free GPU memory (highest first), then by "
    "health/list request latency (lowest first). Unknown free memory ranks last."
)
DISCLAIMER = "Not a capacity guarantee."


def aggregate_models(snapshots: list[NodeSnapshot]) -> list[dict[str, Any]]:
    """Aggregate advertised/loaded model names across online nodes."""

    aggregated: dict[str, dict[str, Any]] = {}
    for node in snapshots:
        if node.status != "online":
            continue
        loaded_names = {
            model.name.casefold() for model in (node.loaded_models or [])
        }
        for model in node.models:
            key = model.name.casefold()
            entry = aggregated.setdefault(
                key,
                {"name": model.name, "nodes": set(), "loaded_on": set()},
            )
            entry["nodes"].add(node.name)
            if key in loaded_names:
                entry["loaded_on"].add(node.name)

    result = []
    for entry in aggregated.values():
        result.append(
            {
                "name": entry["name"],
                "nodes": sorted(entry["nodes"], key=str.casefold),
                "loaded_on": sorted(entry["loaded_on"], key=str.casefold),
            }
        )
    result.sort(key=lambda item: item["name"].casefold())
    return result


def suggest_node(
    snapshots: list[NodeSnapshot],
    model: str,
    *,
    demo: bool = False,
) -> dict[str, Any]:
    """Build a transparent ranking for one selected model."""

    selected = model.strip()
    needle = selected.casefold()
    candidates: list[dict[str, Any]] = []

    for node in snapshots:
        if node.status != "online":
            continue

        advertised = {item.name.casefold() for item in node.models}
        loaded = {
            item.name.casefold() for item in (node.loaded_models or [])
        }
        if needle not in advertised and needle not in loaded:
            continue

        free_vram = None
        if node.gpu and node.gpu.available and node.gpu.free_memory_mb is not None:
            free_vram = node.gpu.free_memory_mb

        is_loaded = needle in loaded
        reasons = [
            "online in this health check",
            "advertises the selected model",
        ]
        if is_loaded:
            reasons.append("reported as loaded in memory")
        if free_vram is not None:
            reasons.append(f"GPU agent reports {free_vram:,} MB free")
        else:
            reasons.append("free GPU memory unknown (no available GPU agent data)")
        if node.latency_ms is not None:
            reasons.append(f"health/list request latency {node.latency_ms:.1f} ms")

        candidates.append(
            {
                "name": node.name,
                "type": node.protocol,
                "latency_ms": node.latency_ms,
                "free_vram_mb": free_vram,
                "free_vram_known": free_vram is not None,
                "loaded": is_loaded,
                "reasons": reasons,
            }
        )

    def sort_key(candidate: dict[str, Any]) -> tuple[int, float, float, str]:
        free_vram = candidate["free_vram_mb"]
        latency = (
            candidate["latency_ms"]
            if candidate["latency_ms"] is not None
            else float("inf")
        )
        if free_vram is not None:
            return (0, -float(free_vram), latency, candidate["name"].casefold())
        return (1, 0.0, latency, candidate["name"].casefold())

    candidates.sort(key=sort_key)
    for index, candidate in enumerate(candidates, start=1):
        candidate["rank"] = index

    return {
        "generated_at": utc_iso(),
        "demo": demo,
        "selected_model": selected,
        "rule": RULE,
        "disclaimer": DISCLAIMER,
        "candidates": candidates,
    }
