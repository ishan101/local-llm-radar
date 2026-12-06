from __future__ import annotations

import pytest

from local_llm_radar.models import agent_gpu_url, ollama_endpoint, openai_models_url


@pytest.mark.parametrize(
    ("base", "suffix", "expected"),
    [
        ("http://127.0.0.1:11434", "tags", "http://127.0.0.1:11434/api/tags"),
        ("http://127.0.0.1:11434/", "tags", "http://127.0.0.1:11434/api/tags"),
        ("http://127.0.0.1:11434/api", "tags", "http://127.0.0.1:11434/api/tags"),
        ("http://127.0.0.1:11434/api/", "tags", "http://127.0.0.1:11434/api/tags"),
        ("http://host/ollama/api/tags", "ps", "http://host/ollama/api/ps"),
        ("http://host/ollama/api/ps/", "tags", "http://host/ollama/api/tags"),
        ("http://host/proxy/ollama", "ps", "http://host/proxy/ollama/api/ps"),
        ("https://host:443/", "tags", "https://host:443/api/tags"),
    ],
)
def test_ollama_endpoint_normalization(base, suffix, expected):
    assert ollama_endpoint(base, suffix) == expected


def test_ollama_endpoint_rejects_unknown_suffix():
    with pytest.raises(ValueError):
        ollama_endpoint("http://host", "models")


@pytest.mark.parametrize(
    ("base", "expected"),
    [
        ("http://127.0.0.1:8000", "http://127.0.0.1:8000/v1/models"),
        ("http://127.0.0.1:8000/", "http://127.0.0.1:8000/v1/models"),
        ("http://127.0.0.1:8000/v1", "http://127.0.0.1:8000/v1/models"),
        ("http://127.0.0.1:8000/v1/", "http://127.0.0.1:8000/v1/models"),
        ("http://127.0.0.1:8000/v1/models", "http://127.0.0.1:8000/v1/models"),
        ("http://host/openai/v1", "http://host/openai/v1/models"),
        ("http://host/api/models/", "http://host/api/models"),
        ("https://host:443/v1", "https://host:443/v1/models"),
    ],
)
def test_openai_models_url_normalization(base, expected):
    assert openai_models_url(base) == expected
    assert "/v1/v1" not in openai_models_url(base)


def test_agent_gpu_url_normalization():
    assert agent_gpu_url("http://127.0.0.1:8766") == "http://127.0.0.1:8766/gpu"
    assert agent_gpu_url("http://127.0.0.1:8766/") == "http://127.0.0.1:8766/gpu"
    assert agent_gpu_url("http://127.0.0.1:8766/gpu") == "http://127.0.0.1:8766/gpu"
    assert agent_gpu_url("http://127.0.0.1:8766/api") == "http://127.0.0.1:8766/api/gpu"
