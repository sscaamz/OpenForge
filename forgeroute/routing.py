"""Pure helpers for turning public model aliases into upstream routes."""

from __future__ import annotations

from dataclasses import dataclass

from .config import AppConfig, Provider


@dataclass(frozen=True)
class UpstreamRoute:
    provider: Provider
    model: str


def resolve_routes(config: AppConfig, alias: str) -> list[UpstreamRoute]:
    """Return the primary route followed by configured fallbacks."""
    route = config.models.get(alias)
    if route is None:
        raise KeyError(alias)

    result = [UpstreamRoute(config.providers[route.provider], route.upstream_model)]
    for fallback in route.fallbacks:
        provider_name, _, model_name = fallback.partition(":")
        result.append(UpstreamRoute(config.providers[provider_name], model_name))
    return result
