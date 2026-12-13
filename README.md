# OpenForge

A small, self-hosted gateway for OpenAI-compatible chat APIs. Point your existing tools at one local endpoint, choose a model alias, and switch providers in a TOML file — without changing clients or handing prompts to another routing service.

**ForgeRoute** is the gateway included in this repository. It uses Python's standard library and has no runtime dependencies.

## Why

- Keep provider credentials on your own machine.
- Use one local API endpoint for cloud APIs, local inference servers, or both.
- Give clients stable model names while changing the provider behind them.
- Configure ordered fallbacks for when a provider is unavailable.
- No accounts, telemetry, hosted control plane, or vendor lock-in.

## Requirements

- Python 3.11 or newer
- One or more OpenAI-compatible API endpoints (Ollama, LM Studio, vLLM, or a hosted provider)

## Quick start

```sh
git clone https://github.com/sscaamz/OpenForge.git
cd OpenForge
cp config.example.toml config.toml
```

Edit `config.toml` with your provider URLs and model names. If using a hosted provider, export its API key:

```sh
export EXAMPLE_API_KEY="your-key"
python -m forgeroute --config config.toml
```

The gateway listens on `127.0.0.1:8787` by default. It can also be installed as a command:

```sh
python -m pip install .
forgeroute --config config.toml
```

Check it:

```sh
curl http://127.0.0.1:8787/health
curl http://127.0.0.1:8787/v1/models
```

Send a chat completion:

```sh
curl http://127.0.0.1:8787/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer local-gateway' \
  -d '{
    "model": "quick",
    "messages": [{"role": "user", "content": "Explain DNS in two sentences."}]
  }'
```

The local bearer token is optional by default. Set `gateway.client_api_key_env` if you want the gateway to require a client token.

## Configuration

See [config.example.toml](config.example.toml).

- **providers** define upstream OpenAI-compatible endpoints.
- **models** define the public model names your clients use.
- **fallbacks** list alternate provider/model pairs in the order they should be tried.

Provider API keys are read from environment variables at runtime. They are never written to logs or returned by the API.

Example:

```toml
[gateway]
host = "127.0.0.1"
port = 8787
timeout_seconds = 90
client_api_key_env = ""

[providers.local]
base_url = "http://127.0.0.1:11434/v1"
api_key_env = ""

[providers.cloud]
base_url = "https://api.example.com/v1"
api_key_env = "EXAMPLE_API_KEY"

[models.quick]
provider = "cloud"
upstream_model = "fast-chat-model"
fallbacks = ["local:small-model"]
```

A fallback is written as `provider-name:upstream-model-name`. The gateway tries the primary route first, then each fallback. Temporary/network errors and upstream 5xx/408/409/425/429 responses trigger fallback. Other upstream 4xx responses are returned directly.

## Client setup

Use these values in any client that supports a custom OpenAI-compatible base URL:

| Setting | Value |
| --- | --- |
| Base URL | `http://127.0.0.1:8787/v1` |
| API key | Any value, unless client authentication is configured |
| Model | A name from the `[models]` section |

## API

- `GET /health` — gateway status
- `GET /v1/models` — configured public model aliases
- `POST /v1/chat/completions` — forwards a chat completion request

Both ordinary and streaming chat-completion responses are forwarded. The gateway changes only the model field to the selected upstream model; it does not rewrite prompts or response content.

## Security notes

- The default bind address is loopback (`127.0.0.1`). Do not expose the gateway to a network or the internet without understanding the risks.
- If binding to a non-loopback address, configure `client_api_key_env` and put the gateway behind an appropriate TLS-terminating reverse proxy.
- Keep provider keys in environment variables; do not commit real credentials to the config file.
- The gateway forwards request bodies to the provider you selected. Review that provider's privacy and retention policy.
- This is a lightweight personal gateway, not a hardened multi-tenant service.

## Development

```sh
python -m unittest discover -s tests -v
python -m forgeroute --help
```

## License

MIT. See [LICENSE](LICENSE).
