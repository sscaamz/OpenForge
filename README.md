# ForgeRoute

ForgeRoute is a lightweight, self-hosted gateway for OpenAI-compatible chat APIs. Point your apps at one local endpoint, give them stable model aliases, and route requests to hosted providers or local inference servers without changing client configuration.

It uses Python's standard library at runtime. No database, account, telemetry service, or hosted control plane is required.

## What it does

- **One endpoint:** OpenAI-compatible `/v1/chat/completions` and `/v1/models`.
- **Model aliases:** expose names such as `quick` or `local`, independently of upstream model IDs.
- **Automatic fallback:** try configured providers in order when a provider is unavailable or overloaded.
- **Retries:** set a bounded retry count and timeout per provider.
- **Streaming:** forwards streaming responses without buffering the full completion.
- **Credential isolation:** provider keys are read from environment variables and never stored in TOML.
- **Optional client authentication:** protect the local gateway with a bearer token.
- **Small footprint:** threaded HTTP server, TOML config, Python 3.11+.

ForgeRoute forwards requests to OpenAI-compatible endpoints. It does not translate provider-specific APIs with incompatible request formats.

## Quick start

Requires Python 3.11 or newer.

```sh
git clone https://github.com/sscaamz/OpenForge.git
cd OpenForge
cp config.example.toml config.toml
python -m pip install .
```

Edit `config.toml` and export the secrets referenced by it:

```sh
export EXAMPLE_API_KEY="your-provider-key"
forgeroute --config config.toml
```

Or run without installing the command:

```sh
python -m forgeroute --config config.toml
```

The default listener is `127.0.0.1:8787`.

## Configure routes

See [config.example.toml](config.example.toml). A provider defines an OpenAI-compatible base URL, an optional API-key environment variable, an optional timeout, and a retry count.

```toml
[gateway]
host = "127.0.0.1"
port = 8787
timeout_seconds = 90
client_api_key_env = "FORGEROUTE_CLIENT_KEY"

[providers.ollama]
base_url = "http://127.0.0.1:11434/v1"
timeout_seconds = 180
max_retries = 0

[providers.cloud]
base_url = "https://api.example.com/v1"
api_key_env = "EXAMPLE_API_KEY"
timeout_seconds = 60
max_retries = 1

[models.quick]
provider = "cloud"
upstream_model = "fast-chat-model"
fallbacks = ["ollama:llama3.2"]

[models.local]
provider = "ollama"
upstream_model = "llama3.2"
```

A fallback is written as `provider-name:upstream-model-name`. ForgeRoute tries the primary route first, then each fallback. Retryable upstream statuses include 408, 409, 425, 429, and 5xx. Network and timeout errors also trigger retries and then fallback. Other upstream 4xx responses are returned directly.

## Connect a client

Use these values in any app that supports a custom OpenAI-compatible base URL:

| Setting | Value |
| --- | --- |
| Base URL | `http://127.0.0.1:8787/v1` |
| API key | Value of `FORGEROUTE_CLIENT_KEY` if client auth is enabled |
| Model | One of the aliases in `[models.*]` |

Example:

```sh
curl http://127.0.0.1:8787/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer YOUR_CLIENT_KEY' \
  -d '{
    "model": "quick",
    "messages": [{"role": "user", "content": "Explain DNS in two sentences."}]
  }'
```

If client authentication is disabled, omit the Authorization header. The default bind address is loopback; do not expose the service publicly without enabling authentication and adding TLS/network controls.

## Endpoints

| Endpoint | Description |
| --- | --- |
| `GET /health` | Liveness check |
| `GET /ready` | Readiness and configured route counts |
| `GET /v1/models` | Public model aliases |
| `POST /v1/chat/completions` | Chat completion proxy |

Request bodies are limited to 10 MiB. Logs include request metadata but never prompt bodies or authorization headers.

## Development

No runtime dependencies are needed. Run the test suite with:

```sh
python -m unittest discover -s tests -v
```

GitHub Actions runs the suite on Python 3.11, 3.12, and 3.13 for pushes and pull requests.

## Security

- Never commit real API keys or a populated `config.toml`.
- Keep the gateway bound to localhost unless you have configured client authentication and network protections.
- Use HTTPS upstream URLs for hosted providers.
- ForgeRoute forwards prompts to the provider selected by your route. Review that provider's privacy and retention policies.
- This is a personal-use gateway, not a hardened multi-tenant service.

## License

MIT. See [LICENSE](LICENSE).
