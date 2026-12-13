"""TOML configuration loading and validation."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class ConfigError(ValueError):
    """Raised when the gateway configuration is invalid."""


@dataclass(frozen=True)
class GatewaySettings:
    host: str = "127.0.0.1"
    port: int = 8787
    timeout_seconds: int = 90
    client_api_key_env: str = ""


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    api_key_env: str = ""
    timeout_seconds: int | None = None
    max_retries: int = 0


@dataclass(frozen=True)
class ModelRoute:
    name: str
    provider: str
    upstream_model: str
    fallbacks: tuple[str, ...] = ()


@dataclass(frozen=True)
class AppConfig:
    gateway: GatewaySettings
    providers: dict[str, Provider]
    models: dict[str, ModelRoute]


def _require_table(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{label} must be a TOML table")
    return value


def _valid_name(name: str, label: str) -> None:
    if not _NAME.fullmatch(name):
        raise ConfigError(f"Invalid {label} name {name!r}; use letters, numbers, '.', '_' or '-'")


def load_config(path: str | Path) -> AppConfig:
    """Load and validate a ForgeRoute TOML configuration."""
    try:
        with Path(path).open("rb") as handle:
            raw = tomllib.load(handle)
    except OSError:
        raise
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Invalid TOML: {exc}") from exc

    gateway_raw = _require_table(raw.get("gateway", {}), "[gateway]")
    host = gateway_raw.get("host", "127.0.0.1")
    port = gateway_raw.get("port", 8787)
    timeout = gateway_raw.get("timeout_seconds", 90)
    client_key_env = gateway_raw.get("client_api_key_env", "")

    if not isinstance(host, str) or not host.strip():
        raise ConfigError("gateway.host must be a non-empty string")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ConfigError("gateway.port must be an integer between 1 and 65535")
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ConfigError("gateway.timeout_seconds must be an integer between 1 and 3600")
    if not isinstance(client_key_env, str):
        raise ConfigError("gateway.client_api_key_env must be a string")

    providers_raw = _require_table(raw.get("providers", {}), "[providers]")
    if not providers_raw:
        raise ConfigError("Configure at least one provider in [providers.<name>]")

    providers: dict[str, Provider] = {}
    for name, value in providers_raw.items():
        _valid_name(name, "provider")
        item = _require_table(value, f"[providers.{name}]")
        base_url = item.get("base_url")
        api_key_env = item.get("api_key_env", "")
        provider_timeout = item.get("timeout_seconds")
        retries = item.get("max_retries", 0)
        if not isinstance(base_url, str) or not base_url.startswith(("http://", "https://")):
            raise ConfigError(f"providers.{name}.base_url must be an http:// or https:// URL")
        if not isinstance(api_key_env, str):
            raise ConfigError(f"providers.{name}.api_key_env must be a string")
        if provider_timeout is not None and (
            type(provider_timeout) is not int or not 1 <= provider_timeout <= 3600
        ):
            raise ConfigError(f"providers.{name}.timeout_seconds must be between 1 and 3600")
        if type(retries) is not int or not 0 <= retries <= 5:
            raise ConfigError(f"providers.{name}.max_retries must be between 0 and 5")
        providers[name] = Provider(
            name, base_url.rstrip("/"), api_key_env, provider_timeout, retries
        )

    models_raw = _require_table(raw.get("models", {}), "[models]")
    if not models_raw:
        raise ConfigError("Configure at least one public model in [models.<alias>]")

    models: dict[str, ModelRoute] = {}
    for name, value in models_raw.items():
        _valid_name(name, "model alias")
        item = _require_table(value, f"[models.{name}]")
        provider = item.get("provider")
        upstream_model = item.get("upstream_model")
        fallbacks = item.get("fallbacks", [])
        if not isinstance(provider, str) or provider not in providers:
            raise ConfigError(f"models.{name}.provider must name a configured provider")
        if not isinstance(upstream_model, str) or not upstream_model.strip():
            raise ConfigError(f"models.{name}.upstream_model must be a non-empty string")
        if not isinstance(fallbacks, list) or any(not isinstance(entry, str) for entry in fallbacks):
            raise ConfigError(f"models.{name}.fallbacks must be an array of 'provider:model' strings")
        for entry in fallbacks:
            fallback_provider, separator, fallback_model = entry.partition(":")
            if not separator or fallback_provider not in providers or not fallback_model.strip():
                raise ConfigError(
                    f"Invalid fallback {entry!r} in models.{name}; expected 'provider:model'"
                )
        models[name] = ModelRoute(name, provider, upstream_model, tuple(fallbacks))

    return AppConfig(
        GatewaySettings(host, port, timeout, client_key_env),
        providers,
        models,
    )
