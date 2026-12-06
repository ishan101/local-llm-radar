# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | Yes |

## Reporting a vulnerability

Please do not open a public issue for a suspected security vulnerability. Once
the repository is published, use GitHub's private security advisory flow for
the repository. Include:

- affected version and operating system;
- a minimal reproduction that does not contain real tokens or private URLs;
- expected and observed behavior;
- impact and any suggested mitigation.

Do not include live credentials, private network addresses, or personal data.
There is no bug bounty program.

## Security model and controls

Local LLM Radar is a single-user local inspection tool, not multi-tenant
software and not a hardened internet-facing service.

- **Loopback by default.** The dashboard and GPU agent bind to `127.0.0.1`
  unless an operator explicitly overrides the host. The Compose file publishes
  to `127.0.0.1` only.
- **Configuration is local and fixed.** Node URLs and agent URLs come from a
  local JSON/YAML file at startup. Browser requests cannot add nodes or edit
  endpoints. All application routes are GET-only.
- **No proxying or generation.** The app does not forward prompts, execute
  models, load models, or download weights.
- **Token handling.** Tokens are read from environment variables named by
  `token_env`. Values are never stored in the config, returned by the API, or
  included in node errors. The API exposes only the environment-variable name
  and whether it is configured.
- **Redirects are disabled.** A redirect response is reported as `unsupported`
  instead of following it, which prevents a bearer token from being forwarded to
  another host.
- **URL validation.** Only `http://` and `https://` are accepted. URLs with
  embedded credentials, query strings, or fragments are rejected.
- **Error redaction.** Configured token values and bearer-looking strings are
  redacted from surfaced transport errors, and errors are truncated.
- **Browser hardening.** The dashboard is same-origin only, uses no CORS, no
  external CDNs, a restrictive Content-Security-Policy, `X-Frame-Options: DENY`,
  and `X-Content-Type-Options: nosniff`.
- **GPU agent.** The agent has no authentication and reports GPU totals only.
  Keep it on loopback. If bound to a private network, place it behind
  operator-managed authentication/TLS or use a trusted private overlay.

## Operator responsibilities

- Keep the dashboard and agent on loopback, or add your own authenticated TLS
  reverse proxy and network controls.
- Use dedicated, least-privilege tokens for upstream model servers.
- Do not commit `config.yaml` or put token values in YAML.
- Verify upstream server certificates; certificate verification cannot be
  disabled by configuration.
- Treat demo mode and the GPU agent as diagnostic tools, not authorization
  boundaries.
- Review Docker port mappings before running Compose. The provided file is
  loopback-only.

## Known limitations

- The dashboard has no user authentication, sessions, CSRF tokens, or rate
  limiting. It is not intended to be exposed to untrusted clients.
- Plain HTTP is used by default on loopback. If you expose the service, handle
  TLS at an operator-controlled layer.
- The optional GPU agent intentionally has no auth. It exposes memory totals
  and GPU names, not arbitrary command execution.
- Upstream model servers may have their own security bugs and auth behavior;
  this project only reads their documented inventory endpoints.
