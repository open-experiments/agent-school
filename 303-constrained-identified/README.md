# 303 · Constrained and Identified

> **Status: identity demonstrated on Rome (RHOAI 3.6, OpenShift 4.22,
> OpenShell 0.1.11, December 7, 2026).** Two OpenShell sandboxes with the same
> image, policy, provider and ServiceAccount call the same MCP tool: one gets
> HTTP 200, the other HTTP 403, decided by each sandbox's own SPIFFE identity.
> Neither sandbox holds a token. A revoked identity stopped working 50 seconds
> after it was disabled. An OpenClaw agent in the allowed sandbox ran a full
> turn through the same route; its twin could not even list the tools.
> Evidence: [QA/](./QA/README.md). The constrained half
> (files, network, syscalls) is course [102](../102-noc-assistant-sandboxed/)'s
> evidence, on the same OpenShell runtime.

```mermaid
flowchart LR
  subgraph NS["namespace openshell-303 · one ServiceAccount for every pod"]
    A["sandbox sbx-a<br/>agent pod: no token, no SPIFFE socket"]
    SA["supervisor of sbx-a<br/>SVID: .../sandbox/default--sbx-a"]
    B["sandbox sbx-b<br/>agent pod: no token, no SPIFFE socket"]
    SB["supervisor of sbx-b<br/>SVID: .../sandbox/default--sbx-b"]
    A --> SA
    B --> SB
  end
  SPIRE["SPIRE<br/>Zero Trust Workload Identity Manager"] -- "JWT-SVID per sandbox" --> SA & SB
  SA & SB -- "SVID as client assertion" --> KC["Keycloak 26.6<br/>client per sandbox"]
  SA -- "token for sandbox-a" --> GW["tools gateway<br/>AuthPolicy: only sandbox-a"]
  SB -- "token for sandbox-b" --> GW
  GW -- "200" --> T["101's noc-telemetry MCP server"]
  GW -. "403 for sandbox-b" .-> X["refused"]
```

## Walkthrough video

A narrated walkthrough (2:55) — the problem, the identity path, and the captured allow, refuse and revoke, replayed from our reference cluster
Rome, on Red Hat OpenShift AI 3.6. Click the poster to play or download:

[![303 · Constrained and Identified — narrated walkthrough](./images/walkthrough-poster.png)](./images/303-constrained-identified.mp4)

![303 architecture](./images/architecture.png)

The same steps, with every command and its captured output, are in the
[execution manual](./MANUAL.md) and in the course's interactive lab on the
[course site](https://open-experiments.github.io/agent-school/).

## What it teaches

1. **A ServiceAccount is not an agent identity.** OpenShell runs every
   sandbox in a namespace, both pods, as one ServiceAccount
   (`openshell-sandbox`). A tool that authorizes by ServiceAccount cannot tell
   two agents apart. Here the identity is the sandbox's own SPIFFE ID.
2. **The identity lives with the guard, not the agent.** Only the supervisor
   pod gets the SPIFFE Workload API socket. The agent's pod never sees an SVID
   or a token; the supervisor trades the SVID for a short-lived token and
   injects it on the way out, as 102's supervisor injects the model key.
3. **Authentication and authorization stay separate.** SPIRE proves who the
   sandbox is. Keycloak turns that proof into a token for that sandbox's
   client. The gateway's AuthPolicy decides what the client may call.
4. **Revocation is as slow as the cache.** Disabling the sandbox's client in
   Keycloak took effect at the next token refresh: 50 seconds here, with a
   60-second token cache. Tune the cache to the revocation time you need.

## The pieces

| Piece | What it is | File |
|---|---|---|
| Identity issuer | Red Hat Zero Trust Workload Identity Manager 1.1.3 (SPIRE), trust domain `rome.narlabs.io` | `00`, `01` |
| Token endpoint | Red Hat build of Keycloak 26.6.9, realm `agents`, SPIFFE identity provider (preview feature) | `02`, `03`, `04`, `kc-client.sh` |
| Sandbox runtime | OpenShell 0.1.11 gateway in `openshell-303`, beside 102's 0.1.2 | `05` |
| One ID per sandbox | `ClusterSPIFFEID` for supervisor pods: `spiffe://rome.narlabs.io/ns/openshell-303/sandbox/<Sandbox name>` | `06` |
| Tool route | New Kuadrant-governed gateway in front of 101's `noc-telemetry`; only `sandbox-a` is authorized | `08` |
| Evidence | Lab Jobs: allow, refuse, what each pod holds, revocation timing | `07`, `09`, `10` |
| Agent turn | 102's OpenClaw image in both sandboxes, the model key and the tool token both injected by the supervisor | `11`, `12` |

Everything is in [deploy/ocp/rome/](./deploy/ocp/rome/); the steps are in the
[manual](./MANUAL.md).

## Relationship to the other courses

| | 102 | **303** |
|---|---|---|
| Sandbox runtime | OpenShell 0.1.2 | OpenShell 0.1.11 |
| What the tool sees | a shared MaaS key | a token for this sandbox's own client |
| Identity | the namespace's ServiceAccount | a SPIFFE ID per sandbox, attested by SPIRE |
| Tool authorization | by host, in the sandbox policy | by host in the policy, and by identity at the gateway (as 301's AuthPolicy, but keyed on the sandbox) |

## What 303 does not do yet

- **Delegate for a user.** OpenShell's `token_exchange` grant (RFC 8693) can
  issue a token that names both the agent and the user; 303 uses
  `client_credentials` only.
- **Use the shared supervisor.** OpenShell 0.1.11's shared supervisor
  (`supervisor_topology: gateway`) fetches SVIDs on behalf of sandboxes it
  does not run in. That needs SPIRE's experimental Broker API: a node-local
  listener, `access_policy = "enforced"`, and RBAC for the broker. The Zero
  Trust Workload Identity Manager 1.1.3 operator has no setting for any of
  them, so 303 runs one supervisor per sandbox. See lesson
  [S-16](../docs/Rome-LessonsLearned-RHOAI-3.6-EA2.md).
- **Capture new file, network or syscall denials.** Those are 102's evidence
  on the same runtime; 303 does not repeat them.
