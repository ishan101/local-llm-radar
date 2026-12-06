"""Configuration loading and validation.

The dashboard is intentionally configured only from a local file. There is no
endpoint for adding or editing nodes at runtime, and URLs can never be supplied
by a browser request.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

TOKEN_ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,63}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.:\-\[\]]+$")


class ConfigError(ValueError):
    """Raised when a configuration file cannot be read or validated."""


def validate_http_url(value: str, field_name: str) -> str:
    """Validate an operator-supplied HTTP(S) URL.

    Credentials embedded in URLs are rejected so that secrets cannot leak into
    logs or dashboards. Query strings and fragments are rejected because these
    values are used as server bases, not as arbitrary request URLs.
    """

    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")

    raw = value.strip()
    if not raw:
        raise ValueError(f"{field_name} must not be empty")
    if any(char.isspace() for char in raw):
        raise ValueError(f"{field_name} must not contain whitespace")

    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"}:
        raise ValueError(f"{field_name} must use http:// or https://")
    if not parts.hostname:
        raise ValueError(f"{field_name} must include a host")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise ValueError(f"{field_name} must not contain embedded credentials")
    if parts.query or parts.fragment:
        raise ValueError(f"{field_name} must not contain a query string or fragment")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError(f"{field_name} has an invalid port") from exc
    if port is not None and not (1 <= port <= 65535):
        raise ValueError(f"{field_name} has an invalid port")

    # Normalize trailing slashes once, here, so every downstream URL builder has
    # a predictable base. A bare origin remains "http://host".
    return raw.rstrip("/")


class NodeConfig(BaseModel):
    """One configured local model server."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=64)
    base_url: str
    type: Literal["ollama", "openai-compatible"]
    token_env: str | None = None
    agent_url: str | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        if not NAME_RE.fullmatch(value):
            raise ValueError(
                "name must start with a letter or digit and contain only "
                "letters, digits, dots, underscores, spaces, or hyphens"
            )
        return value

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        return validate_http_url(value, "base_url")

    @field_validator("agent_url")
    @classmethod
    def _validate_agent_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_http_url(value, "agent_url")

    @field_validator("token_env")
    @classmethod
    def _validate_token_env(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not TOKEN_ENV_RE.fullmatch(value):
            raise ValueError("token_env must be a valid environment variable name")
        return value


class Settings(BaseModel):
    """Validated application settings."""

    model_config = ConfigDict(extra="forbid")

    bind_host: str = "127.0.0.1"
    bind_port: int = Field(default=8765, ge=1, le=65535)
    request_timeout_seconds: float = Field(default=5.0, ge=0.25, le=30.0)
    refresh_interval_seconds: int = Field(default=20, ge=5, le=3600)
    max_concurrency: int = Field(default=8, ge=1, le=64)
    nodes: list[NodeConfig] = Field(min_length=1, max_length=100)

    @field_validator("bind_host")
    @classmethod
    def _validate_bind_host(cls, value: str) -> str:
        value = value.strip()
        if not value or not HOST_RE.fullmatch(value):
            raise ValueError("bind_host must be a plain hostname or IP address")
        return value

    @model_validator(mode="after")
    def _validate_unique_names(self) -> "Settings":
        seen: set[str] = set()
        for node in self.nodes:
            key = node.name.casefold()
            if key in seen:
                raise ValueError(f"duplicate node name: {node.name}")
            seen.add(key)
        return self


def _format_validation_error(exc: ValidationError) -> str:
    """Format pydantic errors without echoing potentially sensitive input."""

    messages: list[str] = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ())) or "config"
        message = str(error.get("msg", "invalid value"))
        messages.append(f"{location}: {message}")
    return "; ".join(messages)


def load_config(path: str | Path) -> Settings:
    """Load JSON or YAML configuration from a local path.

    Files ending in ``.json`` are parsed as JSON. All other suffixes are parsed
    as YAML, which is a superset of JSON in practice and is the documented
    format.
    """

    config_path = Path(path)
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read config file {config_path}") from exc

    try:
        if config_path.suffix.lower() == ".json":
            data: Any = json.loads(text)
        else:
            data = yaml.safe_load(text)
    except json.JSONDecodeError as exc:
        # Do not echo the source document: a user may have accidentally put a
        # credential in the file despite the documented token_env design.
        raise ConfigError(
            f"cannot parse config file {config_path.name}: invalid JSON at "
            f"line {exc.lineno}, column {exc.colno}"
        ) from exc
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = ""
        if mark is not None:
            where = f" at line {mark.line + 1}, column {mark.column + 1}"
        problem = getattr(exc, "problem", None) or "invalid YAML"
        raise ConfigError(
            f"cannot parse config file {config_path.name}: {problem}{where}"
        ) from exc

    if not isinstance(data, dict):
        raise ConfigError("config root must be a mapping/object")

    try:
        return Settings.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(_format_validation_error(exc)) from exc


def token_for(node: NodeConfig) -> str | None:
    """Resolve a bearer token from the environment. Never logs the value."""

    if not node.token_env:
        return None
    value = os.environ.get(node.token_env)
    return value if value else None


def configured_secrets(settings: Settings) -> set[str]:
    """Return configured token values for redaction, and nothing else."""

    secrets: set[str] = set()
    for node in settings.nodes:
        value = token_for(node)
        if value:
            secrets.add(value)
    return secrets


def public_node_auth(node: NodeConfig) -> dict[str, Any]:
    """Describe auth for the API without returning the credential value."""

    return {
        "mode": "bearer_env" if node.token_env else "none",
        "env_var": node.token_env,
        "configured": token_for(node) is not None,
    }
