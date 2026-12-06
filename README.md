# Local LLM Radar

A read-only local dashboard for seeing what is running on your own Ollama and
OpenAI-compatible model servers.

Local LLM Radar polls a fixed list of servers from a local JSON/YAML file,
normalizes their model inventories, and renders a small vanilla-JS dashboard.
It does not proxy requests, generate text, download models, route traffic, or
call a paid API. It has no concept of a browser-supplied server URL.

- Version: **0.1.0**
- License: MIT
- Python: **3.11+**
- Default bind: **127.0.0.1:8765**

## Why

When several local inference servers share a machine or a small lab network, it
is easy to lose track of which server is reachable, which models it advertises,
and which models are actually loaded. Local LLM Radar gives you one bounded,
GET-only health check and a readable inventory view.

## Features

- Concurrent, per-node probes with bounded timeouts and failure isolation.
- **Ollama** support: `/api/tags` for available models, `/api/ps` for loaded
  models.
- **OpenAI-compatible** support: `/v1/models` for availability only. Loaded
  status is explicitly reported as unavailable.
- Normalized status values: `online`, `offline`, `unauthorized`, `unsupported`.
- Base-URL normalization: trailing slashes are tolerated and `/v1` is never
  duplicated (`http://host:8000/v1` becomes `http://host:8000/v1/models`).
- Per-node UTC last-success timestamp and health/list request latency in
  milliseconds. This is **not** inference speed or throughput.
- Token auth from environment variables only. Token values are never written
  to the config, logs, errors, or API output.
- Redirects are never followed, so an auth header cannot be forwarded to an
  arbitrary host.
- Optional loopback GPU agent that reads memory totals from `nvidia-smi`; GPU
  data is shown as unknown when the agent or driver is unavailable.
- Summary counts, node cards, model filtering, an explicit refresh button, and
  auto-refresh.
- A transparent, rule-based recommendation for a selected model. It lists
  online nodes that advertise the model, ordered by known free GPU memory then
  health latency. It is explicitly **not a capacity guarantee**.
- Deterministic demo mode labeled `DEMO` in both the HTML UI and JSON API. Demo
  mode performs no network probes.
- Responsive, keyboard-operable dashboard with no external CDNs, fonts, or
  assets.
- Dockerfile and loopback-bound Compose file.

## Screenshot

![Local LLM Radar demo dashboard](docs/demo-dashboard.jpeg)

Captured from the actual `--demo` UI. All nodes, models, and GPU values in this
screenshot are simulated and labelled `DEMO` in the interface.

## Quick start

```bash
python -m venv .venv
```

Activate the virtual environment:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

Install with development tools:

```bash
pip install -e ".[dev]"
```

### Start the demo (simulated data, no network)

```bash
python -m local_llm_radar --demo
```

Open <http://127.0.0.1:8765>. The page and `/api/dashboard` response are marked
`DEMO` / `"demo": true`.

### Start with a real config

```bash
cp config.example.yaml config.yaml
# edit config.yaml for your local servers
python -m local_llm_radar --config config.yaml
```

The dashboard binds to `127.0.0.1:8765` by default. If no `--config` is given,
the CLI also looks for `config.yaml`, `config.yml`, or `config.json` in the
current directory.

## Configuration

Configuration is read only from a local file at startup. There is no API for
adding nodes, editing endpoints, or changing a URL from the browser.

```yaml
bind_host: 127.0.0.1
bind_port: 8765
request_timeout_seconds: 5
refresh_interval_seconds: 20
max_concurrency: 8

nodes:
  - name: local-ollama
    base_url: http://127.0.0.1:11434
    type: ollama
    # token_env: OLLAMA_API_TOKEN
    agent_url: http://127.0.0.1:8766

  - name: local-vllm
    base_url: http://127.0.0.1:8000/v1
    type: openai-compatible
    # token_env: LOCAL_LLM_TOKEN
```

| Key | Default | Meaning |
| --- | --- | --- |
| `bind_host` | `127.0.0.1` | Dashboard bind address. Keep loopback unless you provide your own access control. |
| `bind_port` | `8765` | Dashboard bind port. |
| `request_timeout_seconds` | `5` | Per-request timeout for node and GPU-agent checks (0.25–30). |
| `refresh_interval_seconds` | `20` | Default UI auto-refresh interval (5–3600). The UI can choose another interval. |
| `max_concurrency` | `8` | Maximum nodes probed at once. |
| `nodes[].name` | required | Unique display name. |
| `nodes[].base_url` | required | HTTP(S) base URL. Credentials, query strings, and fragments are rejected. |
| `nodes[].type` | required | `ollama` or `openai-compatible`. |
| `nodes[].token_env` | optional | Name of an environment variable containing a bearer token. The value is never stored. |
| `nodes[].agent_url` | optional | Base URL of a configured local GPU agent. |

Unknown keys and duplicate node names are rejected. Files ending in `.json`
are parsed as JSON; other suffixes are parsed as YAML. `config.example.yaml`
contains no credentials.

### URL normalization

| Configured base | Ollama endpoint | OpenAI-compatible endpoint |
| --- | --- | --- |
| `http://host:11434` | `/api/tags`, `/api/ps` | `/v1/models` |
| `http://host:11434/` | `/api/tags`, `/api/ps` | `/v1/models` |
| `http://host:8000/v1` | n/a | `/v1/models` |
| `http://host:8000/v1/` | n/a | `/v1/models` |
| `http://host/proxy/ollama` | `/proxy/ollama/api/tags` | n/a |

### Environment-variable authentication

`token_env` names an environment variable; it never contains the token itself.
When the variable is set, requests include `Authorization: Bearer <token>`.
If the variable is named but not set, the node is reported as `unauthorized`
without making a request.

```powershell
# Windows PowerShell
$env:OLLAMA_API_TOKEN = "paste-local-token-here"
python -m local_llm_radar --config config.yaml
```

```bash
# macOS / Linux
export OLLAMA_API_TOKEN="paste-local-token-here"
python -m local_llm_radar --config config.yaml
```

Do not put tokens in YAML, commit them, or paste them into issues. The API
returns only the environment-variable name and whether it is configured.

## GPU agent (optional)

The agent is a separate read-only FastAPI process that reports NVIDIA memory
totals from `nvidia-smi`:

```bash
python -m local_llm_radar.agent --port 8766
```

Default bind is `127.0.0.1:8766`. It exposes:

- `GET /gpu` — totals, used, free, per-GPU rows, or `available: false` with an
  error when `nvidia-smi` is missing/unavailable.
- `GET /health` — process health.

Add `agent_url: http://127.0.0.1:8766` to a node. The dashboard only contacts
agent URLs that appear in the local config. GPU data is never inferred from the
model server itself.

### GPU agent security

The agent has **no authentication** and reports GPU totals only. Its default
loopback bind is intentional. If you deliberately bind it beyond loopback, use
it only on a trusted private network or behind operator-secured transport such
as an authenticated TLS reverse proxy or a private overlay network. Do not
publish it to the internet.

## Docker

The Compose service runs demo mode and publishes the port on loopback only:

```bash
docker compose up --build
```

Open <http://127.0.0.1:8765>. The mapping is
`127.0.0.1:8765:8765`; it does not bind the dashboard to public interfaces.

To use a real config, mount it and override the command. The container must
listen on `0.0.0.0`, but the host-side publish remains loopback-only:

```bash
docker compose build
docker compose run --rm --service-ports \
  -v "${PWD}/config.yaml:/config/config.yaml:ro" \
  radar local-llm-radar --config /config/config.yaml --host 0.0.0.0
```

On Windows PowerShell (one line):

```powershell
docker compose build
docker compose run --rm --service-ports -v "${PWD}/config.yaml:/config/config.yaml:ro" radar local-llm-radar --config /config/config.yaml --host 0.0.0.0
```

A container cannot reach the host's `127.0.0.1`; point `base_url` at a
host-reachable address or use an explicitly reviewed host-network setup. Do not
publish the service publicly.

## API

All routes are read-only GETs. There is no request body or endpoint mutation.

| Route | Purpose |
| --- | --- |
| `GET /` | Dashboard HTML. |
| `GET /api/health` | Process status, version, demo flag. |
| `GET /api/dashboard` | Summary, aggregated models, and normalized node snapshots. |
| `GET /api/dashboard?refresh=1` | Force a fresh probe instead of the short-lived cache. |
| `GET /api/suggestions?model=NAME` | Transparent node ranking for one selected model. |

Security headers include a restrictive Content-Security-Policy. FastAPI's
interactive docs are disabled because their default assets are CDN-hosted; the
dashboard itself uses only local static files. The OpenAPI document remains at
`/api/openapi.json`.

### Demo response sample

The following is a trimmed response from a real demo run. Values are simulated
and labeled `"demo": true`.

```json
{
  "generated_at": "2026-12-06T03:32:17Z",
  "demo": true,
  "version": "0.1.0",
  "read_only": true,
  "refresh_interval_seconds": 10,
  "request_timeout_seconds": 5.0,
  "latency_note": "latency_ms is the health/list request time, not inference speed or throughput.",
  "summary": {
    "total": 6,
    "online": 3,
    "offline": 1,
    "unauthorized": 1,
    "unsupported": 1,
    "models": 5,
    "loaded_models": 2,
    "gpu_nodes": 2
  },
  "nodes": [
    {
      "name": "demo-ollama-a",
      "base_url": "http://127.0.0.1:11434",
      "type": "ollama",
      "status": "online",
      "error": null,
      "latency_ms": 18.4,
      "checked_at": "2026-12-06T03:32:17Z",
      "last_success_at": "2026-12-06T03:32:17Z",
      "loaded_supported": true,
      "gpu": {
        "available": true,
        "total_memory_mb": 24576,
        "used_memory_mb": 9216,
        "free_memory_mb": 15360,
        "source": "demo"
      },
      "auth": {
        "mode": "none",
        "env_var": null,
        "configured": false
      }
    }
  ]
}
```

`GET /api/suggestions?model=llama3.1:8b` in demo mode returns candidates in
free-VRAM order (`demo-ollama-a`, `demo-ollama-b`, then the node with unknown
free GPU memory) and the literal disclaimer `Not a capacity guarantee.`

## How the suggestion works

For the selected model, the server:

1. Drops nodes that are not currently `online`.
2. Keeps only nodes that advertise the model (available or loaded).
3. Sorts by known free GPU memory, highest first.
4. Uses health/list latency, lowest first, as the tie-breaker.
5. Places nodes with unknown free memory after nodes with known memory.
6. Returns the rule, per-candidate reasons, and `Not a capacity guarantee.`

It does not benchmark inference, inspect model compatibility, account for queue
depth, context length, quantization, CPU RAM, or multi-GPU topology. Treat it
as a starting point for an operator decision.

## Supported platforms

- Windows, macOS, and Linux with Python 3.11 or newer.
- Ollama servers reachable over HTTP(S).
- OpenAI-compatible servers that expose `GET /v1/models`.
- GPU metrics only on NVIDIA hosts where `nvidia-smi` is installed and working.
  AMD, Intel, and Apple GPU metrics are not currently supported.
- Docker images build on Linux (`python:3.11-slim`).

## Testing

```bash
pip install -e ".[dev]"
pytest -q
```

The suite uses `httpx.MockTransport` for all node and agent responses. It does
not contact real model servers, download weights, or require credentials. It
includes an integration test that starts the demo app on a loopback port and
verifies `GET /` and `GET /api/dashboard` over real HTTP, then stops the server.

Automated tests do not exercise browser interactions. Keyboard navigation,
responsive layout, and visual behavior should be checked manually in a browser.

## Limitations

- Read-only: no prompt execution, model loading/unloading, proxying, or routing.
- No history database; the last successful check is retained in memory only and
  resets when the process restarts.
- OpenAI-compatible APIs expose availability, not loaded/resident status.
- Ollama loaded status depends on `/api/ps`; servers that do not implement it
  are still shown as online with loaded status unknown.
- The dashboard has no authentication and is intended for loopback use. Do not
  expose it to an untrusted network. There is no cloud deployment mode.
- HTTPS uses the system trust store; there is no option to disable certificate
  verification. Bearer tokens are the only supported auth scheme.
- Redirects are intentionally not followed. A server behind a redirect is shown
  as `unsupported` rather than silently forwarding a token.
- Polling only; no streaming or WebSocket updates.
- GPU values are only as current as `nvidia-smi` at request time.

## Project layout

```text
src/local_llm_radar/
  agent.py        Optional loopback GPU agent
  app.py          FastAPI app, routes, dashboard JSON
  cli.py          Command-line entry point
  config.py       JSON/YAML loading and validation
  demo.py         Deterministic DEMO data
  gpu.py          nvidia-smi reader and agent client
  models.py       Snapshots, timestamps, redaction, URL builders
  probes.py       Ollama and OpenAI-compatible probes
  radar.py        Concurrency, timeouts, cache, last-success retention
  ranking.py      Rule-based suggestion
  static/         Vanilla HTML/CSS/JS dashboard
tests/            pytest suite with mock transports
```

## License

MIT. See [LICENSE](LICENSE).
