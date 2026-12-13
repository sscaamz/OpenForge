"""Command-line entry point for ForgeRoute."""

from __future__ import annotations

import argparse
import os
from http.server import ThreadingHTTPServer

from . import __version__
from .config import ConfigError, load_config
from .server import GatewayHandler


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="forgeroute",
        description="A local gateway for OpenAI-compatible model APIs.",
    )
    parser.add_argument("--config", default="config.toml", help="Path to TOML config (default: config.toml)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args()

    try:
        config = load_config(args.config)
    except (ConfigError, OSError) as exc:
        parser.error(str(exc))

    if config.gateway.client_api_key_env and not os.environ.get(config.gateway.client_api_key_env):
        parser.error(
            f"client API key environment variable {config.gateway.client_api_key_env!r} is not set"
        )

    GatewayHandler.config = config
    server = ThreadingHTTPServer((config.gateway.host, config.gateway.port), GatewayHandler)
    server.daemon_threads = True
    print(
        f"ForgeRoute {__version__} listening on "
        f"http://{config.gateway.host}:{config.gateway.port}"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping ForgeRoute.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
