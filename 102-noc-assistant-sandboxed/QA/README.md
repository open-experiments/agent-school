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
server. MCP over stdio inside the sandbox was not tried.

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

- **No agent has answered a question inside the sandbox.** OpenClaw is
  installed in the image but was not configured or run; every check above
  used `curl` and shell commands.
- **Inference with an injected key is only half shown.** The placeholder
  is swapped for the real key on the MaaS API (`/v1/models`: 401 without,
  200 with). A chat completion also succeeded, but on Rome the model route
  currently accepts any caller (lessons-learned M-1), so that call proves
  nothing about the key.
- The provider reaches MaaS over the in-cluster HTTP listener. HTTPS to
  `maas.apps.<domain>` failed inside the sandbox (`NET:FAIL`): the proxy
  does not trust the router's self-signed certificate, and no setting for
  a private upstream CA was found.
- **Which mechanism denied each read.** `/home` (mode 755) being unreadable
  points at Landlock; `/etc/shadow` and writes under `/usr` would also fail
  on plain Unix permissions for a non-root UID. The Landlock enforcement
  level on this kernel was not queried.
- **MCP over stdio inside the sandbox** (the course's open question) was not
  tested; the lab reaches the MCP server over HTTP.
- The deny log (`openshell logs --source sandbox`) returned no "denied"
  lines for the blocked calls; not investigated.
- The gateway was installed with three legacy `--set` flags from an older
  guide; the manifest here uses the plain install from OpenShell's OpenShift
  doc. The two are believed equivalent on 0.1.2 but only the first was run.
