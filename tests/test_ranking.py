from __future__ import annotations

from local_llm_radar.models import GPUInfo, ModelRecord, NodeSnapshot, utc_iso
from local_llm_radar.ranking import aggregate_models, suggest_node


def snapshot(
    name,
    status="online",
    models=(),
    loaded=(),
    free_vram=None,
    latency=10.0,
):
    gpu = None
    if free_vram is not None:
        total = 24_576
        gpu = GPUInfo(
            available=True,
            total_memory_mb=total,
            used_memory_mb=total - free_vram,
            free_memory_mb=free_vram,
            checked_at=utc_iso(),
        )
    return NodeSnapshot(
        name=name,
        base_url=f"http://{name}.local:11434",
        protocol="ollama",
        status=status,
        latency_ms=latency,
        checked_at=utc_iso(),
        last_success_at=utc_iso() if status == "online" else None,
        models=[ModelRecord(model) for model in models],
        loaded_models=[ModelRecord(model) for model in loaded],
        loaded_supported=True,
        gpu=gpu,
    )


def test_ranking_known_free_vram_then_latency_then_unknown():
    nodes = [
        snapshot("A", models=["shared"], free_vram=10_000, latency=50.0),
        snapshot("B", models=["shared"], free_vram=12_000, latency=80.0),
        snapshot("E", models=["shared"], free_vram=12_000, latency=20.0),
        snapshot("C", models=["shared"], free_vram=None, latency=1.0),
        snapshot(
            "D",
            status="offline",
            models=["shared"],
            free_vram=99_999,
            latency=0.1,
        ),
    ]
    result = suggest_node(nodes, "shared")

    assert [candidate["name"] for candidate in result["candidates"]] == [
        "E",
        "B",
        "A",
        "C",
    ]
    assert [candidate["rank"] for candidate in result["candidates"]] == [1, 2, 3, 4]
    assert result["candidates"][0]["free_vram_mb"] == 12_000
    assert result["candidates"][-1]["free_vram_known"] is False
    assert result["disclaimer"] == "Not a capacity guarantee."
    assert "known free GPU memory" in result["rule"]
    assert "latency" in result["rule"]


def test_ranking_excludes_nodes_that_do_not_advertise_model():
    nodes = [
        snapshot("A", models=["llama"], free_vram=8_000),
        snapshot("B", models=["other"], free_vram=24_000),
        snapshot("C", status="unauthorized", models=["llama"]),
    ]
    result = suggest_node(nodes, "llama")
    assert [candidate["name"] for candidate in result["candidates"]] == ["A"]


def test_ranking_is_case_insensitive_and_marks_loaded():
    nodes = [
        snapshot(
            "A",
            models=["Llama3.1:8B"],
            loaded=["llama3.1:8b"],
            free_vram=8_000,
        )
    ]
    result = suggest_node(nodes, "llama3.1:8b")
    candidate = result["candidates"][0]
    assert candidate["name"] == "A"
    assert candidate["loaded"] is True
    assert any("loaded" in reason for reason in candidate["reasons"])
    assert any("free" in reason for reason in candidate["reasons"])


def test_ranking_has_empty_candidates_when_model_absent():
    result = suggest_node([snapshot("A", models=["llama"])], "missing")
    assert result["candidates"] == []
    assert result["selected_model"] == "missing"
    assert result["disclaimer"] == "Not a capacity guarantee."


def test_aggregate_models_unique_and_loaded_on():
    nodes = [
        snapshot("A", models=["alpha", "beta"], loaded=["alpha"]),
        snapshot("B", models=["beta", "gamma"], loaded=["beta"]),
        snapshot("C", status="offline", models=["delta"]),
    ]
    models = aggregate_models(nodes)
    by_name = {item["name"]: item for item in models}

    assert [item["name"] for item in models] == ["alpha", "beta", "gamma"]
    assert by_name["beta"]["nodes"] == ["A", "B"]
    assert by_name["beta"]["loaded_on"] == ["B"]
    assert by_name["alpha"]["loaded_on"] == ["A"]
    assert "delta" not in by_name
