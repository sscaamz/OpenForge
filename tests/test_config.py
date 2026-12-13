from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from forgeroute.config import ConfigError, load_config
from forgeroute.routing import resolve_routes


VALID = """
[gateway]
host = "127.0.0.1"
port = 8787
timeout_seconds = 30

[providers.local]
base_url = "http://127.0.0.1:11434/v1"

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

    def test_loads_valid_config(self):
        config = self.load_text(VALID)
        self.assertEqual(config.gateway.port, 8787)
        self.assertEqual(config.models["fast"].upstream_model, "provider-model")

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


if __name__ == "__main__":
    unittest.main()
