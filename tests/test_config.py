from __future__ import annotations

import json

import pytest

from local_llm_radar.config import (
    ConfigError,
    Settings,
    configured_secrets,
    load_config,
    public_node_auth,
)

CONFIG_YAML = """
bind_host: 127.0.0.1
bind_port: 8765
request_timeout_seconds: 3.5
refresh_interval_seconds: 30
max_concurrency: 4
nodes:
  - name: lab-ollama
    base_url: http://127.0.0.1:11434/
    type: ollama
    token_env: LAB_TOKEN
    agent_url: http://127.0.0.1:8766/
  - name: lab-openai
    base_url: http://127.0.0.1:8000/v1
    type: openai-compatible
"""


def write(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def test_load_yaml_config(tmp_path):
    settings = load_config(write(tmp_path, "config.yaml", CONFIG_YAML))
    assert settings.bind_port == 8765
    assert settings.request_timeout_seconds == 3.5
    assert settings.max_concurrency == 4
    assert [node.name for node in settings.nodes] == ["lab-ollama", "lab-openai"]
    assert settings.nodes[0].base_url == "http://127.0.0.1:11434"
    assert settings.nodes[0].agent_url == "http://127.0.0.1:8766"
    assert settings.nodes[0].token_env == "LAB_TOKEN"
    assert settings.nodes[1].type == "openai-compatible"


def test_load_json_config(tmp_path):
    data = {
        "bind_port": 9000,
        "nodes": [
            {
                "name": "json-node",
                "base_url": "https://gpu-box.local:8443/v1/",
                "type": "openai-compatible",
            }
        ],
    }
    settings = load_config(write(tmp_path, "config.json", json.dumps(data)))
    assert isinstance(settings, Settings)
    assert settings.bind_port == 9000
    assert settings.nodes[0].base_url == "https://gpu-box.local:8443/v1"


def test_rejects_non_http_scheme(tmp_path):
    content = CONFIG_YAML.replace("http://127.0.0.1:11434", "ftp://127.0.0.1:11434")
    with pytest.raises(ConfigError, match="http"):
        load_config(write(tmp_path, "bad.yaml", content))


def test_rejects_embedded_credentials_without_echoing_them(tmp_path):
    content = CONFIG_YAML.replace(
        "http://127.0.0.1:11434", "http://user:hunter2@127.0.0.1:11434"
    )
    with pytest.raises(ConfigError) as excinfo:
        load_config(write(tmp_path, "bad.yaml", content))
    assert "credentials" in str(excinfo.value)
    assert "hunter2" not in str(excinfo.value)


def test_rejects_query_and_fragment(tmp_path):
    for suffix in ("?x=1", "#frag"):
        content = CONFIG_YAML.replace(
            "http://127.0.0.1:11434", "http://127.0.0.1:11434" + suffix
        )
        with pytest.raises(ConfigError):
            load_config(write(tmp_path, "bad.yaml", content))


def test_rejects_duplicate_names(tmp_path):
    content = CONFIG_YAML.replace("lab-openai", "lab-ollama")
    with pytest.raises(ConfigError, match="duplicate"):
        load_config(write(tmp_path, "bad.yaml", content))


def test_rejects_unknown_fields(tmp_path):
    content = CONFIG_YAML + "\nunexpected_setting: true\n"
    with pytest.raises(ConfigError, match="unexpected_setting"):
        load_config(write(tmp_path, "bad.yaml", content))


def test_rejects_empty_nodes(tmp_path):
    with pytest.raises(ConfigError, match="nodes"):
        load_config(write(tmp_path, "bad.yaml", "nodes: []\n"))


def test_rejects_invalid_token_env_name(tmp_path):
    content = CONFIG_YAML.replace("LAB_TOKEN", "not a var")
    with pytest.raises(ConfigError, match="token_env"):
        load_config(write(tmp_path, "bad.yaml", content))


def test_rejects_invalid_agent_url(tmp_path):
    content = CONFIG_YAML.replace("http://127.0.0.1:8766", "file:///etc/passwd")
    with pytest.raises(ConfigError, match="agent_url"):
        load_config(write(tmp_path, "bad.yaml", content))


def test_rejects_invalid_bind_host(tmp_path):
    content = CONFIG_YAML.replace("bind_host: 127.0.0.1", "bind_host: http://x")
    with pytest.raises(ConfigError, match="bind_host"):
        load_config(write(tmp_path, "bad.yaml", content))


def test_config_error_for_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "absent.yaml")


def test_config_error_for_bad_json(tmp_path):
    with pytest.raises(ConfigError, match="cannot parse"):
        load_config(write(tmp_path, "bad.json", "{not json"))


def test_token_value_is_not_in_config_or_public_auth(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_TOKEN", "super-secret-value")
    settings = load_config(write(tmp_path, "config.yaml", CONFIG_YAML))
    serialized = settings.model_dump_json()
    assert "super-secret-value" not in serialized
    assert settings.nodes[0].token_env == "LAB_TOKEN"

    auth = public_node_auth(settings.nodes[0])
    assert auth == {"mode": "bearer_env", "env_var": "LAB_TOKEN", "configured": True}
    assert "super-secret-value" not in json.dumps(auth)
    assert configured_secrets(settings) == {"super-secret-value"}


def test_missing_token_env_is_not_configured(monkeypatch):
    monkeypatch.delenv("ABSENT_TOKEN", raising=False)
    from local_llm_radar.config import NodeConfig

    node = NodeConfig(
        name="tokenless",
        base_url="http://127.0.0.1:11434",
        type="ollama",
        token_env="ABSENT_TOKEN",
    )
    assert public_node_auth(node)["configured"] is False
    assert configured_secrets(Settings(nodes=[node])) == set()


def test_defaults_are_loopback():
    settings = Settings(
        nodes=[
            {
                "name": "default-node",
                "base_url": "http://127.0.0.1:11434",
                "type": "ollama",
            }
        ]
    )
    assert settings.bind_host == "127.0.0.1"
    assert settings.bind_port == 8765
    assert settings.request_timeout_seconds == 5.0
    assert settings.refresh_interval_seconds == 20


def test_shipped_example_config_is_valid():
    from pathlib import Path

    example = Path(__file__).resolve().parents[1] / "config.example.yaml"
    settings = load_config(example)
    assert [node.type for node in settings.nodes] == ["ollama", "openai-compatible"]
    assert settings.bind_host == "127.0.0.1"
