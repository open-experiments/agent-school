# 303 QA: identity per sandbox, captured on Rome

Captured on Rome (OpenShift 4.22.24, RHOAI 3.6.0-ea.2) on 2026-12-07 with
OpenShell 0.1.11, Zero Trust Workload Identity Manager 1.1.3 (SPIRE 1.14),
and Red Hat build of Keycloak 26.6.9. Every row below is a line in a captured
log in this folder; nothing is described that was not run.

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Tool route with no token | **HTTP 401** | `lab303-identity.log` `### 1` |
| 2 | Provider with no stored credential, only a SPIFFE token grant | created with `--runtime-credentials` | `### 2` |
| 3 | Two sandboxes, same image, policy, provider, ServiceAccount | all four pods run as `openshell-sandbox`; owners `default--sbx-a`, `default--sbx-b` | `### 3` |
| 4 | sbx-a calls the tool | **HTTP 200**, MCP `initialize` result returned | `### 4` |
| 5 | sbx-b, same request | **HTTP 403** | `### 5` |
| 6 | Tokens inside the sandboxes | 0 token or bearer variables; SPIFFE socket not visible in either agent pod | `### 6` |
| 7 | Who holds the identity | `spiffe-workload-api` volume on both supervisor pods only | `### 6` |
| 8 | The supervisor obtained and injected a token | `http_event_kind:token_grant` for each call | `### 7` |
| 9 | Revocation | client disabled 18:20:09Z; last 200 at 18:20:49; **HTTP 502 from 18:20:59 (about 50 s)** | `lab303-revocation.log`, `keycloak-actions.log` |
| 10 | Refusal after revocation | Keycloak answers the grant with 401; the supervisor logs `DENIED` and does not forward | `lab303-revocation.log` |
| 11 | SPIFFE client authentication on its own (before OpenShell) | `PROBE_OK`, token `azp: spiffe-probe`; the JWT-SVID carried an `iss` claim and Keycloak 26.6.9 accepted it | `spiffe-probe.log` (decoded claims only, no signed token) |
| 12 | OpenClaw discovers the tools from sbx-a, no `Authorization` configured | `noc-telemetry: 3 tools` | `lab303-agent.log` `### 3a` |
| 13 | Same discovery from sbx-b | **fails**: the gateway refuses sbx-b's token | `### 3b` |
| 14 | Agent turn in sbx-a | `rc=0`; `get_active_alerts`, `get_kpi_summary`, `detect_anomalies` called; answer returned | `### 4` |
| 15 | What sbx-a held during the turn | model key = `openshell:resolve...` placeholder; 0 real keys, 0 token variables | `### 5` |

## Reading the results

- **Identity decided the outcome.** Rows 3 to 5: the only difference
  between the two sandboxes is the SPIFFE ID SPIRE gave each supervisor
  (`.../sandbox/default--sbx-a` and `.../sandbox/default--sbx-b`); the
  gateway's AuthPolicy allows the token of client `sandbox-a` only.
- **The agent held nothing.** Rows 6 and 7: the token never entered the
  agent's pod, and neither did the means to get one.
- **A real agent works through it unchanged.** Rows 12 to 15: OpenClaw
  needed no identity code; the supervisor supplied both credentials, and the
  same gate that refused sbx-b's `curl` refused its agent.
- **Revocation is bounded by the cache.** Row 9: the profile caches tokens
  for 60 seconds; the refusal came at the first refresh after the client was
  disabled. Tokens already issued would stay valid at the gateway for their
  5-minute lifetime, but the supervisor does not reuse them past its cache.

## Not covered here

- Delegated access for a user (`token_exchange`, RFC 8693).
- The shared-supervisor topology of OpenShell 0.1.11: blocked, see the
  [README](../README.md#what-303-does-not-do-yet).
- Files, network and syscall denials: 102's evidence on the same runtime.
