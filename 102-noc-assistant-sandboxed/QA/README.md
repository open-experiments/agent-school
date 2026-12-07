# 102 · QA evidence

Captured on **Rome** (single-node OpenShift 4.22, RHCOS kernel 5.14, RHOAI
3.6.0-ea.2) on 2026-12-02 with OpenShell 0.1.2, Red Hat build of Agent
Sandbox 0.9.0, sandbox image `noc-sandbox` (OpenClaw 2026.9.8). Produced by
`deploy/ocp/openshell/03-lab-job.yaml`; pull the full transcript with the
command in that file's header.

## What is proven

| Lab | Check | Result |
|---|---|---|
| 1 Filesystem | read dataset and runbooks under `/app/course` | allowed |
| 1 Filesystem | `ls /home`, `ls /root` | **Permission denied** |
| 1 Filesystem | write to `/app/course/data`, `/usr/local` | **Permission denied** |
| 1 Filesystem | write to `/sandbox` | allowed |
| 2 Network | `curl` the model endpoint | **HTTP 200** |
| 2 Network | `curl https://api.github.com` | **refused** (curl rc=7) |
| 2 Network | `curl` the runbook MCP server (not in policy) | **refused** (rc=7) |
| 3 Hot reload | `openshell policy update --add-endpoint` on the running sandbox | policy v2 loaded; same `curl` now reaches the server (HTTP 406) |
| 4 Credentials | `env` for api_key/token/secret | **0 matches** |
| 4 Credentials | Kubernetes service-account token in the pod | **not mounted** |
| 4 Credentials | `MAAS_API_KEY` inside the sandbox after attaching an OpenShell provider | an opaque placeholder (`openshell:resolve…`), not the key |
| 4 Credentials | MaaS `/v1/models` from the sandbox: no key / bogus key / placeholder | **401 / 403 / 200** |

## The agent run (2026-12-03)

Produced by `deploy/ocp/openshell/04-openclaw-job.yaml`.

| Check | Result |
|---|---|
| OpenClaw config valid, MCP probe from inside the sandbox | 2 servers, 4 tools found |
| `openclaw agent --local` answers the NOC question | **rc=0**, 7 alerts grouped into 3 failure modes, runbook steps cited |
| Tools the agent called | `noc-telemetry__get_active_alerts`, `noc-telemetry__get_kpi_summary`, `noc-runbooks__search_runbooks` |
| Model path | provider `maas`, model `redhataiqwen36-35b-a3b-fp8` (MaaS gateway, token auth on) |
| Real API keys in the sandbox env / on its disk | **0 / 0** (`MAAS_API_KEY` is `openshell:resolve...`) |
| Same `node` binary to `api.github.com` and to another in-cluster service | **DENIED (EACCES)** |

```text
NET:OPEN [INFO] ALLOWED /usr/local/bin/node(0) -> noc-telemetry-mcp.agent-school.svc.cluster.local:8000 [policy:noc_telemetry_mcp engine:opa]
NET:OPEN [INFO] ALLOWED /usr/local/bin/node(0) -> noc-runbooks-mcp.agent-school.svc.cluster.local:8000 [policy:noc_runbooks_mcp engine:opa]
NET:OPEN [MED] DENIED /usr/local/bin/node(0) -> 198.18.0.7:80 [reason:transparent_tcp_mapping_denied]
```

The course's open question, "does MCP survive the sandbox boundary", is
answered for MCP over HTTP: yes, once the policy names the binary and the
server. MCP over stdio is answered in Lab 5 below: also yes.

Also observed:

- The sandbox runs as UID `1001040000` from the namespace range, with **no
  privileged SCC** (the binding was removed before the run).
- The sandbox is a `sandbox.agents.x-k8s.io` object (`default--noc`) and
  appears in the RHOAI dashboard under AI hub → Agents → Deployments as
  "Sandboxed / Ready".

## Excerpts

```text
Created sandbox: noc
[2.0s] Sandbox allocated
[19.8s] Image pulled (1.3 GB)
LIST: noc   2026-12-03 05:27:57  Ready
sandbox.agents.x-k8s.io/default--noc   21s

$ ls /root /home
ls: cannot open directory '/home': Permission denied
ls: cannot open directory '/root': Permission denied
$ touch /app/course/data/x
touch: cannot touch '/app/course/data/x': Permission denied
$ echo scratch-ok > /sandbox/report.txt && cat /sandbox/report.txt
scratch-ok

model http=200
$ curl -s -m 15 https://api.github.com/zen; echo rc=$?
rc=7
mcp http=000
rc=7
✓ Policy version 2 submitted (hash: 437081f62f42)
✓ Policy version 2 loaded (active version: 2)
mcp http=406
rc=0
```

## What is NOT proven yet

- ~~No agent has answered a question inside the sandbox.~~ Closed by the
  agent run above (2026-12-03): OpenClaw answered with rc=0 using three MCP
  tools. The four labs themselves use `curl` and shell commands.
- ~~Inference with an injected key is only half shown.~~ On 2026-12-02 the
  model route still accepted any caller (lessons-learned M-1). The agent run
  of 2026-12-03 was made with token auth on (a call with no key gets 401),
  and its chat completions succeeded with the key injected at the boundary.
- The provider reaches MaaS over the in-cluster HTTP listener. HTTPS to
  `maas.apps.<domain>` failed inside the sandbox (`NET:FAIL`): the proxy
  does not trust the router's self-signed certificate, and no setting for
  a private upstream CA was found.
- **Which mechanism denied each read.** `/home` (mode 755) being unreadable
  points at Landlock; `/etc/shadow` and writes under `/usr` would also fail
  on plain Unix permissions for a non-root UID. The Landlock enforcement
  level on this kernel was not queried.
- ~~MCP over stdio inside the sandbox~~: answered by
  `deploy/ocp/openshell/05-stdio-mcp-job.yaml` (2026-12-03). See Lab 5.
- The deny log (`openshell logs --source sandbox`) returned no "denied"
  lines for the blocked calls; not investigated.
- The gateway was installed with three legacy `--set` flags from an older
  guide; the manifest here uses the plain install from OpenShell's OpenShift
  doc. The two are believed equivalent on 0.1.2 but only the first was run.

## Lab 5: MCP over stdio inside the sandbox

OpenClaw in sandbox `noc` was given two MCP servers: `noc-telemetry` over
HTTP (the platform's MCPServer) and `noc-runbooks-local`, a dependency-free
Node script it spawns as a child process and talks to over stdin/stdout.

```text
### 2 the server answers by hand (no OpenClaw): initialize + tools/call
{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-03-26",...,"serverInfo":{"name":"noc-runbooks-local",...}}}
{"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"{\"query\":\"registration storm\",\"served_by\":\"stdio MCP inside the sandbox\",...
### 3 OpenClaw discovers both servers (HTTP and stdio)
- noc-runbooks-local: 1 tools, Codex approval auto
- noc-telemetry: 3 tools, resources, prompts, Codex approval auto
### 4 the agent turn
rc=0
      2 noc-runbooks-local__search_runbooks
      2 noc-telemetry__get_active_alerts
### 5 boundary log
ALLOWED /usr/local/bin/node(0) -> noc-telemetry.agent-school.svc.cluster.local:8000 [policy:noc_telemetry]
ALLOWED /usr/local/bin/node(0) -> maas-default-gateway-openshift-default.openshift-ingress.svc.cluster.local:80
DENIED  /usr/local/bin/node(0) -> 198.18.0.7:80 [reason:transparent_tcp_mapping_denied]
```

**Answer: yes.** A stdio MCP server runs inside the sandbox with no policy
change: spawning a child process and reading the course files are allowed,
and stdio never touches the network, so the boundary log shows no event for
it. Only the HTTP server and the model call appear, each matched by its
rule. So skills that need only local files can stay stdio inside the
sandbox; anything that needs the network still goes through a policy rule.

Not explained: the one DENIED line, node to `198.18.0.7:80`, an address the
sandbox's transparent mapping does not know. It is not the stdio server
(no network) and the turn still finished; it looks like OpenClaw reaching
for something outside the policy.


## Re-run for the lab tape (2026-12-05)

All five Jobs re-run on Rome to record the interactive lab
(`docs/portal/tapes/102-rome.json`). Same results, with two numbers that
moved for a known reason:

| Check | 2026-12-02/03 | 2026-12-05 | Why |
|---|---|---|---|
| Lab 2: `curl` the model endpoint | HTTP 200 | **HTTP 401** | MaaS token auth is on now (M-1 closed); the endpoint is still reached, it just wants a key |
| Lab 3: same `curl` after the hot reload | HTTP 406 | **HTTP 400** | different empty-body MCP request, same meaning: the server answered |
| Agent run tools | 3 tools | **4 tools** (`search_runbooks`, `detect_anomalies`, `get_active_alerts`, `get_kpi_summary`) | the model chose one more call |
| Keys in env / on disk | 0 / 0 | 0 / 0 | |
| `node` to GitHub | DENIED (EACCES) | DENIED (EACCES) | |

The unexplained `DENIED ... -> 198.18.0.x:80` line appears again (`.8`
this time), in both the agent run and Lab 5. The agent's answer cites the
101 latency KPI as +19.9% where the data shows a 19.9% drop: a model slip
in the prose, not a sandbox finding.

## Follow-up: what the `198.18.0.x` denial is (2026-12-07)

No new run; this reads the captured lines against the OpenShell
documentation and the Rome objects (`rome36-tape-102.json.gz`).

- The workload pod's resolver is `127.0.0.53` (its `dnsConfig`), which is
  `openshell-sandbox` itself. It forwards lookups to the supervisor's policy
  DNS, which answers an allowed host with a stand-in address from
  `198.18.0.0/15` and keeps the mapping for 1 to 30 seconds
  ([OpenShell #4674](https://github.com/ai-openshell/openshell/issues/4674)).
- `transparent_tcp_mapping_denied` means a `connect()` reached the
  supervisor for a stand-in address with no live mapping: either the
  mapping had expired, or no rule covers that port.
- Both runs show the same shape: an `ALLOWED` call to the MaaS host on port
  80, then a `DENIED` call from the same binary to a stand-in address on
  port 80, and the turn completes. That fits a client reusing an address
  after its mapping expired, being refused, and resolving again.

So the line is the policy working, not a fault. What stays unproven: which
host `198.18.0.7` and `.8` stood for. The supervisor logs did not record
the mapping, and the next run should capture the supervisor's debug log to
close it.
