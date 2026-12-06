# Changelog

All notable changes to this project are documented in this file.

## [0.1.0] - 2026-12-06

### Added

- Local JSON/YAML configuration with URL, scheme, credential, token-env, and
  duplicate-name validation.
- Concurrent, bounded probes for Ollama (`/api/tags`, `/api/ps`) and
  OpenAI-compatible (`/v1/models`) servers.
- Normalized `online`, `offline`, `unauthorized`, and `unsupported` states with
  per-node error isolation, UTC last-success timestamps, and health/list request
  latency.
- Bearer token support from environment variables with redaction in errors and
  API output; redirects are not followed.
- Optional loopback GPU agent backed by `nvidia-smi`, plus dashboard GPU memory
  display with explicit unknown states.
- Vanilla HTML/CSS/JS dashboard with summary counts, node cards, model filter,
  manual refresh, auto-refresh, and rule-based node suggestions with an explicit
  capacity disclaimer.
- Deterministic demo mode labeled in the UI and API, performing no network
  probes.
- Dockerfile and loopback-bound Docker Compose service.
- pytest suite covering configuration, protocol normalization, failures,
  redaction, ranking, API shape, demo labeling, and a real loopback HTTP demo
  server check.
- MIT license, security policy, contribution guide, and GitHub Actions CI for
  Python 3.11.
