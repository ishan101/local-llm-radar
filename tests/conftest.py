from __future__ import annotations

import pytest

from local_llm_radar.config import NodeConfig, Settings


@pytest.fixture
def node_factory():
    def factory(**overrides):
        data = {
            "name": "test-node",
            "base_url": "http://127.0.0.1:11434",
            "type": "ollama",
        }
        data.update(overrides)
        return NodeConfig(**data)

    return factory


@pytest.fixture
def settings_factory(node_factory):
    def factory(nodes=None, **overrides):
        data = {"nodes": nodes if nodes is not None else [node_factory()]}
        data.update(overrides)
        return Settings(**data)

    return factory
