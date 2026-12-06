# Contributing

Thanks for considering a contribution. This project is a focused, read-only
local dashboard; keeping its scope small is part of the design.

## Development setup

```bash
python -m venv .venv
```

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

```bash
pip install -e ".[dev]"
pytest -q
python -m local_llm_radar --demo
```

Open <http://127.0.0.1:8765> to check the UI.

## What fits the project

Good contributions include:

- bug fixes and clearer error handling;
- protocol normalization fixes for documented Ollama/OpenAI-compatible
  inventory endpoints;
- accessibility, responsive-layout, and keyboard improvements;
- tests that use `httpx.MockTransport` or in-process ASGI transports;
- documentation corrections and deployment safety notes;
- additional local GPU reader support when it does not add telemetry or paid
  services.

Out of scope: inference proxying, prompt generation, model downloads or
management actions, remote access features, paid APIs, cloud deployment,
telemetry, and browser-supplied server URLs.

## Tests

- Run `pytest -q` before opening a pull request.
- Do not contact real model servers, real GPU agents, or external networks in
  tests. Use `httpx.MockTransport` or ASGI transports.
- Do not use real tokens or private endpoints in fixtures, examples, or logs.
- Add regression tests for behavior changes.
- The demo-server test starts a real loopback server and stops it again; keep
  it deterministic and bounded.

Browser interaction is not automated. If you change the dashboard, include a
short manual verification note covering keyboard operation, narrow viewport
layout, refresh, auto-refresh, filter, and the suggestion panel.

## Code style

- Python 3.11+, standard library typing syntax, `from __future__ import
  annotations`.
- Keep API response shapes stable and documented in the README.
- Keep the frontend dependency-free: no CDNs, no build step, no external fonts.
- Never log token values or return exception internals to clients.
- Keep the suggestion rule transparent and clearly labeled as a heuristic.
- Update `CHANGELOG.md` for user-visible changes.

## Pull requests

- Keep changes focused and explain the user-visible effect.
- Include the test command and result.
- Mention any limitations or untested browser behavior rather than claiming
  coverage you did not verify.
- By contributing, you agree that your contribution is licensed under the MIT
  license used by this project.

## Security

Do not report vulnerabilities in a public pull request or issue. See
[SECURITY.md](SECURITY.md).
