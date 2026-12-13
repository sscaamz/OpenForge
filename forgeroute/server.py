"""HTTP server that forwards OpenAI-compatible chat completion requests."""

from __future__ import annotations

import hmac
import json
import os
import socket
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from typing import Any

from .config import AppConfig
from .routing import UpstreamRoute, resolve_routes


_MAX_BODY = 10 * 1024 * 1024
_RETRYABLE_STATUS = {408, 409, 425, 429}


def _json_bytes(value: dict[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class GatewayHandler(BaseHTTPRequestHandler):
    """Request handler shared by the threaded gateway server."""

    config: AppConfig
    server_version = "ForgeRoute"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep logs useful without ever printing request bodies or credentials.
        print(f"{self.log_date_time_string()} {self.client_address[0]} {fmt % args}")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = _json_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        env_name = self.config.gateway.client_api_key_env
        if not env_name:
            return True
        expected = os.environ.get(env_name, "")
        supplied = self.headers.get("Authorization", "")
        if supplied.startswith("Bearer "):
            supplied = supplied[7:]
        return bool(expected) and hmac.compare_digest(expected, supplied)

    def do_GET(self) -> None:
        if not self._authorized():
            self._send_json(401, {"error": {"message": "Invalid or missing API key", "type": "authentication_error"}})
            return

        if self.path == "/health":
            self._send_json(200, {"status": "ok", "service": "forgeroute"})
            return
        if self.path == "/ready":
            self._send_json(200, {
                "status": "ready",
                "providers": len(self.config.providers),
                "models": len(self.config.models),
            })
            return
        if self.path == "/v1/models":
            self._send_json(
                200,
                {
                    "object": "list",
                    "data": [
                        {"id": name, "object": "model", "owned_by": "local-gateway"}
                        for name in sorted(self.config.models)
                    ],
                },
            )
            return
        self._send_json(404, {"error": {"message": "Not found", "type": "not_found"}})

    def do_POST(self) -> None:
        if not self._authorized():
            self._send_json(401, {"error": {"message": "Invalid or missing API key", "type": "authentication_error"}})
            return
        if self.path != "/v1/chat/completions":
            self._send_json(404, {"error": {"message": "Not found", "type": "not_found"}})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": {"message": "Invalid Content-Length", "type": "invalid_request_error"}})
            return
        if length < 1 or length > _MAX_BODY:
            status = 413 if length > _MAX_BODY else 400
            self._send_json(status, {"error": {"message": "Request body is empty or too large", "type": "invalid_request_error"}})
            return

        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"error": {"message": "Request body must be valid JSON", "type": "invalid_request_error"}})
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("messages"), list) or not payload["messages"]:
            self._send_json(400, {"error": {"message": "Expected a JSON object with a non-empty messages array", "type": "invalid_request_error"}})
            return
        alias = payload.get("model")
        if not isinstance(alias, str):
            self._send_json(400, {"error": {"message": "A model alias is required", "type": "invalid_request_error"}})
            return

        try:
            routes = resolve_routes(self.config, alias)
        except KeyError:
            self._send_json(404, {"error": {"message": f"Unknown model alias: {alias}", "type": "model_not_found"}})
            return

        payload = dict(payload)
        wants_stream = payload.get("stream") is True
        last_error: tuple[int, bytes, str] | None = None

        for route in routes:
            upstream_payload = dict(payload, model=route.model)
            attempts = route.provider.max_retries + 1
            for attempt in range(attempts):
                try:
                    response = self._open_upstream(route, upstream_payload)
                except urllib.error.HTTPError as exc:
                    body = exc.read()
                    content_type = exc.headers.get("Content-Type", "application/json")
                    last_error = (exc.code, body, content_type)
                    if exc.code in _RETRYABLE_STATUS or exc.code >= 500:
                        if attempt + 1 < attempts:
                            continue
                        break
                    self._send_upstream_error(*last_error)
                    return
                except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                    message = str(getattr(exc, "reason", exc))
                    last_error = (
                        502,
                        _json_bytes({"error": {"message": message, "type": "upstream_error"}}),
                        "application/json",
                    )
                    if attempt + 1 < attempts:
                        continue
                    break

                self._copy_upstream_response(response, stream=wants_stream)
                return

        if last_error is None:
            last_error = (
                502,
                _json_bytes({"error": {"message": "No upstream route succeeded", "type": "upstream_error"}}),
                "application/json",
            )
        self._send_upstream_error(*last_error)

    def _open_upstream(self, route: UpstreamRoute, payload: dict[str, Any]):
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if payload.get("stream") else "application/json",
        }
        if route.provider.api_key_env:
            api_key = os.environ.get(route.provider.api_key_env)
            if not api_key:
                raise urllib.error.URLError(
                    f"Environment variable {route.provider.api_key_env!r} is not set"
                )
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(
            f"{route.provider.base_url}/chat/completions",
            data=_json_bytes(payload),
            headers=headers,
            method="POST",
        )
        timeout = route.provider.timeout_seconds or self.config.gateway.timeout_seconds
        return urllib.request.urlopen(request, timeout=timeout)

    def _send_upstream_error(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _copy_upstream_response(self, response, stream: bool) -> None:
        with response:
            status = getattr(response, "status", 200)
            content_type = response.headers.get("Content-Type", "application/json")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            for name in ("x-request-id", "openai-processing-ms", "retry-after"):
                value = response.headers.get(name)
                if value:
                    self.send_header(name, value)
            if stream:
                self.send_header("Connection", "close")
                self.close_connection = True
                self.end_headers()
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            else:
                body = response.read()
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
