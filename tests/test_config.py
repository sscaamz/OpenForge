from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from forgeroute.config import ConfigError, load_config
from forgeroute.routing import resolve_routes


VALID = """
[gateway]
host = "127.0.0.1"
port = 8787
timeout_seconds = 30

[providers.local]
base_url = "http://127.0.0.1:11434/v1"
max_retries = 2
timeout_seconds = 15

[providers.remote]
base_url = "https://api.example.test/v1"
api_key_env = "REMOTE_KEY"

[models.fast]
provider = "remote"
upstream_model = "provider-model"
fallbacks = ["local:small-model"]
"""


class ConfigTests(unittest.TestCase):
    def load_text(self, text: str):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text(text, encoding="utf-8")
            return load_config(path)

    def test_loads_valid_config_and_provider_options(self):
        config = self.load_text(VALID)
        self.assertEqual(config.gateway.port, 8787)
        self.assertEqual(config.models["fast"].upstream_model, "provider-model")
        self.assertEqual(config.providers["local"].max_retries, 2)
        self.assertEqual(config.providers["local"].timeout_seconds, 15)

    def test_resolves_primary_and_fallback(self):
        config = self.load_text(VALID)
        routes = resolve_routes(config, "fast")
        self.assertEqual([route.provider.name for route in routes], ["remote", "local"])
        self.assertEqual([route.model for route in routes], ["provider-model", "small-model"])

    def test_rejects_unknown_provider(self):
        with self.assertRaisesRegex(ConfigError, "configured provider"):
            self.load_text(VALID.replace('provider = "remote"', 'provider = "missing"'))

    def test_rejects_invalid_port(self):
        with self.assertRaisesRegex(ConfigError, "port"):
            self.load_text(VALID.replace("port = 8787", "port = 70000"))

    def test_rejects_malformed_fallback(self):
        with self.assertRaisesRegex(ConfigError, "Invalid fallback"):
            self.load_text(VALID.replace('["local:small-model"]', '["broken"]'))

    def test_rejects_excessive_retries(self):
        with self.assertRaisesRegex(ConfigError, "max_retries"):
            self.load_text(VALID.replace("max_retries = 2", "max_retries = 6"))

    def test_missing_config_file_is_not_hidden(self):
        with self.assertRaises(FileNotFoundError):
            load_config("/path/that/does/not/exist/forgeroute.toml")


if __name__ == "__main__":
    unittest.main()
