from __future__ import annotations

import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from forgeroute.config import AppConfig, GatewaySettings, ModelRoute, Provider
from forgeroute.server import GatewayHandler, _json_bytes


class FakeUpstream(BaseHTTPRequestHandler):
    requests = []
    primary_failures_remaining = 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        type(self).requests.append((body, self.headers.get("Authorization")))
        status = 200
        if body["model"] == "primary-model" and type(self).primary_failures_remaining:
            type(self).primary_failures_remaining -= 1
            status = 503
        payload = json.dumps({"model": body["model"], "choices": []}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upstream = ThreadingHTTPServer(("127.0.0.1", 0), FakeUpstream)
        cls.upstream_thread = threading.Thread(target=cls.upstream.serve_forever, daemon=True)
        cls.upstream_thread.start()
        cls.upstream_url = f"http://127.0.0.1:{cls.upstream.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.upstream.shutdown()
        cls.upstream.server_close()
        cls.upstream_thread.join(timeout=2)

    def setUp(self):
        FakeUpstream.requests = []
        FakeUpstream.primary_failures_remaining = 0
        self.config = AppConfig(
            GatewaySettings("127.0.0.1", 0, 3, "FORGEROUTE_TEST_KEY"),
            {
                "primary": Provider("primary", self.upstream_url, "UPSTREAM_TEST_KEY", 3, 0),
                "backup": Provider("backup", self.upstream_url, "", 3, 0),
            },
            {"chat": ModelRoute("chat", "primary", "primary-model", ("backup:backup-model",))},
        )
        GatewayHandler.config = self.config
        self.gateway = ThreadingHTTPServer(("127.0.0.1", 0), GatewayHandler)
        self.gateway_thread = threading.Thread(target=self.gateway.serve_forever, daemon=True)
        self.gateway_thread.start()
        self.url = f"http://127.0.0.1:{self.gateway.server_port}"

    def tearDown(self):
        self.gateway.shutdown()
        self.gateway.server_close()
        self.gateway_thread.join(timeout=2)

    def request(self, path, body=None, token="client-secret"):
        headers = {"Authorization": f"Bearer {token}"}
        data = json.dumps(body).encode() if body is not None else None
        return urlopen(Request(self.url + path, data=data, headers=headers), timeout=3)

    def test_health_requires_client_auth(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.url + "/health", timeout=3)
        self.assertEqual(caught.exception.code, 401)
        with patch.dict(os.environ, {"FORGEROUTE_TEST_KEY": "client-secret"}):
            response = self.request("/health")
            self.assertEqual(json.loads(response.read())["status"], "ok")

    def test_models_and_ready_endpoints(self):
        with patch.dict(os.environ, {"FORGEROUTE_TEST_KEY": "client-secret"}):
            models = json.loads(self.request("/v1/models").read())
            self.assertEqual(models["data"][0]["id"], "chat")
            ready = json.loads(self.request("/ready").read())
            self.assertEqual(ready["status"], "ready")
            self.assertEqual(ready["providers"], 2)

    def test_routes_to_primary_and_sends_upstream_key(self):
        with patch.dict(os.environ, {
            "FORGEROUTE_TEST_KEY": "client-secret",
            "UPSTREAM_TEST_KEY": "provider-secret",
        }):
            response = self.request("/v1/chat/completions", {
                "model": "chat", "messages": [{"role": "user", "content": "hello"}]
            })
        result = json.loads(response.read())
        self.assertEqual(result["model"], "primary-model")
        self.assertEqual(FakeUpstream.requests[0][1], "Bearer provider-secret")

    def test_falls_back_to_next_provider(self):
        FakeUpstream.primary_failures_remaining = 1
        with patch.dict(os.environ, {
            "FORGEROUTE_TEST_KEY": "client-secret",
            "UPSTREAM_TEST_KEY": "provider-secret",
        }):
            response = self.request("/v1/chat/completions", {
                "model": "chat", "messages": [{"role": "user", "content": "hello"}]
            })
        self.assertEqual(json.loads(response.read())["model"], "backup-model")
        self.assertEqual([item[0]["model"] for item in FakeUpstream.requests],
                         ["primary-model", "backup-model"])

    def test_retries_provider_before_using_fallback(self):
        self.config.providers["primary"] = Provider(
            "primary", self.upstream_url, "UPSTREAM_TEST_KEY", 3, 1
        )
        GatewayHandler.config = self.config
        FakeUpstream.primary_failures_remaining = 1
        with patch.dict(os.environ, {
            "FORGEROUTE_TEST_KEY": "client-secret",
            "UPSTREAM_TEST_KEY": "provider-secret",
        }):
            response = self.request("/v1/chat/completions", {
                "model": "chat", "messages": [{"role": "user", "content": "hello"}]
            })
        self.assertEqual(json.loads(response.read())["model"], "primary-model")
        self.assertEqual([item[0]["model"] for item in FakeUpstream.requests],
                         ["primary-model", "primary-model"])

    def test_unknown_model_returns_404(self):
        with patch.dict(os.environ, {"FORGEROUTE_TEST_KEY": "client-secret"}):
            with self.assertRaises(HTTPError) as caught:
                self.request("/v1/chat/completions", {
                    "model": "missing", "messages": [{"role": "user", "content": "hi"}]
                })
        self.assertEqual(caught.exception.code, 404)


class ServerHelperTests(unittest.TestCase):
    def test_json_encoding_is_compact_and_utf8(self):
        encoded = _json_bytes({"message": "café", "count": 2})
        self.assertIn("café".encode(), encoded)
        self.assertNotIn(b" ", encoded)


if __name__ == "__main__":
    unittest.main()
