# Rome — RHOAI 3.6.0-ea.2 Lessons Learned

Continues `Rome-LessonsLearned-RHOAI-EA.md` (3.5). Each entry: symptom, cause,
fix. Manifests are in `shared/manifests/rome/rhoai-3.6/`.

## Supersedes EA-1: Authorino TLS is ON again

**Symptom.** With the 3.5 workaround (Authorino listener TLS off), every call
to `/maas-api/*` returned HTTP 500 and Gen AI studio → API keys failed with
"invalid character 'I'".
**Cause.** MaaS's gateway gets an EnvoyFilter from odh-model-controller
(`maas-default-gateway-authn-ssl`) that speaks TLS to Authorino. Other
gateways get Kuadrant's plaintext cluster. One listener cannot serve both.
**Fix.** Apply the same TLS cluster patch to `netops-gateway` and
`openshift-ai-inference` (`authorino-tls.yaml`), then turn listener TLS on.
The patch uses `ADD` at priority -1, so it lands before Kuadrant's own
cluster; the `MERGE` attempt recorded under EA-1 is the one that did not work.

## P-1 — LLMInferenceService needs a Gateway it does not create

**Symptom.** "non-existent Gateway openshift-ingress/openshift-ai-inference".
**Fix.** Create it (`gateways.yaml`).

## P-2 — Gateways never Programmed on SNO

**Symptom.** `Programmed=False, AddressNotAssigned`; LLMInferenceService
"Gateways are not ready"; MaaS wizard "No Gateways found".
**Cause.** No LoadBalancer on single-node bare metal.
**Fix.** Annotate the Gateway `networking.istio.io/service-type: ClusterIP`.

## P-3 — MaaS chat returns 500 while /v1/models works

**Symptom.** 10-second timeout, gateway log `ext_proc_error_gRPC_error_14`.
**Cause.** The operator's `payload-processing` NetworkPolicy only admits
`data-science-gateway`; `payload-pre-processing` has no policy at all.
**Fix.** `networkpolicies.yaml` (additive; operator policy untouched).

## P-4 — MaaSModelRef "no AITenant found for any gateway"

**Cause.** The model's HTTPRoute was attached only to the inference gateway.
**Fix.** List both gateways in `spec.router.gateway.refs`.
Path-based URL works: `/<namespace>/<model>/v1/chat/completions`.

## P-5 — 3.5 → 3.6 adoption leftovers

Operator-managed objects with immutable or duplicated fields (selectors,
Service ports) block reconcile: delete the object and let the operator
recreate it. MLflow: remove the duplicate `MLFLOW_SERVER_ENABLE_JOB_EXECUTION`
env from the CR. Dashboard: hard-reload the browser after the MLflow
migration or the Experiments / Prompts pages keep saying "unavailable".

## G-1 — Playground server restarts every few seconds

**Symptom.** Dozens of `lsd-genai-playground-*` pods and ReplicaSets, dialog
stuck on "Creating playground".
**Cause.** The OGX operator auto-includes `odh-trusted-ca-bundle` and
concatenates its two keys in map order, which is random. The generated CA
bundle ConfigMap changes on every reconcile, the change triggers the next
reconcile, and each change rolls the Deployment.
**Fix (workaround).** One single-key bundle and hide the two-key one from the
operator:

```bash
N=agent-school
{ oc -n $N get cm odh-trusted-ca-bundle -o jsonpath='{.data.ca-bundle\.crt}'; echo
  oc -n $N get cm odh-trusted-ca-bundle -o jsonpath='{.data.odh-ca-bundle\.crt}'; echo
  oc -n $N get cm ogx-router-ca-bundle  -o jsonpath='{.data.ca-bundle\.crt}'; } > /tmp/trust.crt
oc -n $N create configmap genai-playground-trust --from-file=ca-bundle.crt=/tmp/trust.crt
oc -n $N label configmap genai-playground-trust ogx.io/watch=true
oc -n $N patch ogxserver lsd-genai-playground --type json -p \
  '[{"op":"replace","path":"/spec/tls/trust/caCertificates","value":[{"key":"ca-bundle.crt","name":"genai-playground-trust"}]}]'
oc -n $N label configmap odh-trusted-ca-bundle ogx.io/watch-
```

If the dashboard re-adds the label (for example after changing the
Playground's models), remove it again.

## G-2 — Guardrails block every message with a reasoning model

**Symptom.** "Content was flagged by guardrails" on any input.
**Cause.** The NeMo self-check gives the judge 200 tokens. A thinking model
spends them on reasoning and returns empty content (`finish_reason=length`),
which counts as a block. Editing `max_tokens` in the `guardrail-placeholder`
ConfigMap has no effect; the limit comes with the request.
**Fix.** Serve the model with thinking off by default:
`--default-chat-template-kwargs='{"enable_thinking":false}'` (keep the single
quotes inside `VLLM_ADDITIONAL_ARGS`; without them the shell strips the JSON
quotes and vLLM exits with "invalid loads value").

## G-3 — The Playground owns the ConfigMap name `llama-stack-config`

**Symptom.** "configmaps llama-stack-config already exists" on *Add to
playground* in a project that runs course 302's hand-rolled Llama Stack.
**Fix.** 302 now uses `llama-stack-config-302`.

## G-4 — MCP servers for the Playground

Servers are listed from ConfigMap `gen-ai-aa-mcp-servers` in
`redhat-ods-applications` (key = display name, value = JSON with `url`,
`description`, `transport`). In the Playground a server must be connected
**and ticked**; otherwise the model answers with invented tool output.

## C-1 — Courses still pointed at the model that was stopped

After the move to one-GPU Qwen, every course overlay still named the Kimi
endpoint, so agent Jobs had no model. All overlays now use the Qwen
in-cluster URL. Places the model is named, all of which must change together:

| Where | Used by |
|---|---|
| Secret `llm-credentials` in `agent-school` | 101, 201, 301 diagnostic and planning agents |
| Secret `llm-credentials` in `think-tank` | 301 think-tank (separate namespace, easy to miss) |
| `302-energy-optimizer/agent/run.yaml` (`model_id`) + `VLLM_URL` on `llama-stack` | Llama Stack for 301 judges and 302 |
| `LS_MODEL` on `judge-agent`, `plan-judge-agent`, `job-optimize` | 301 and 302 judges, 302 optimizer |

**Silent failure to watch for.** With the think-tank still on the dead
endpoint, Planning returned an empty plan (`steps: []`, co-decision `noop`)
and `smoke-loop` and the drill still exited 0. A passing 301 smoke job is not
proof of a working loop: check that the drill's plan has steps and that
`CODECISION` shows `scored_steps` greater than 0.

## M-1 — A model deployed with token auth off is open on the MaaS gateway too

**Symptom.** `https://maas.apps.<domain>/<ns>/<model>/v1/chat/completions`
answers with no key and with a bogus key (HTTP 200). Only `/v1/models`
(the MaaS API) returns 401.
**Cause.** Deploying with "token authentication" off makes
odh-model-controller create a route-level AuthPolicy with anonymous access
(`<model>-kserve-route-authn`). Route-level rules override the gateway-level
defaults, including MaaS's `maas-gateway-auth`. Publishing that model through
MaaS therefore adds a key-free public URL; subscriptions and keys govern
nothing on the path-based URL.
**Fix (applied on Rome).** Token auth on for the model
(`security.opendatahub.io/enable-auth: "true"`); the anonymous route policy
disappears and the gateway policies apply. Result on both MaaS URLs:
no key 401, unknown key 403, valid key 200. Every caller now holds its own
MaaS API key in a Secret, minted by `maas-keys.yaml`:

| Caller | Secret | Key name in MaaS |
|---|---|---|
| Course agents 101, 201, 202, 301 | `agent-school/llm-credentials` | `course-agents` (plan `agents-standard`) |
| 301 think-tank | `think-tank/llm-credentials` | `think-tank` |
| Llama Stack (301 judges, 302) | `agent-school/llama-stack-maas` | `llama-stack` |
| Playground and guardrails | `agent-school/playground-maas` | `playground` |
| MLflow server-side judges | `redhat-ods-applications/mlflow-maas` | `mlflow` |
| OpenShell sandbox (102) | `openshell/maas-key` | (your own key) |

The in-cluster gateway `openshift-ai-inference` now answers 401 to MaaS keys:
it accepts Kubernetes tokens only. Point callers at the MaaS gateway's
in-cluster listener (M-2). The MLflow key is not minted by `maas-keys.yaml`
(it lives in the platform namespace): mint it the same way and set the
MLflow CR's `OPENAI_*` / `HOSTED_VLLM_*` env with `valueFrom.secretKeyRef`.

## G-5 — Output guardrail flags harmless lines of a normal answer

**Symptom.** With *Model output guardrails* on, a normal tool-grounded answer
shows "Content was flagged by guardrails".
**Cause.** The dashboard checks the streamed answer **one line at a time**,
with a built-in prompt it sends inline on every request (NeMo logs
`check request for config None`). A bare heading such as
`**1. REGISTRATION_STORM (CRITICAL)**`, judged with no context, is blocked:
20 of 20 times at low temperature. The same line inside the whole answer
passes 20 of 20.
**What does not work.** Editing ConfigMap `guardrail-placeholder`: the
Playground never reads its prompts (this is also why the max_tokens edit in
G-2 did nothing).
**Fix.** Make every line carry its own context. System prompt v3 asks for
full sentences that start with the part name ("FINDINGS: two alerts...") and
no headings. Measured on the built-in prompt: bare labels blocked up to 3 in
10, full-sentence lines 0 in 180; harmful lines still blocked 50 in 50. Live:
37 output checks on the full NOC answer, none flagged.
**Also measured.** Adding one "this may be a fragment of a technical answer"
sentence to the guardrail prompt removes the false positives too (0 in 160),
but only a client that sends its own config can use it.

## E-1 — 302 GenAI eval: `'NoneType' object has no attribute 'to_json'`

**Symptom.** `mlflow.genai.evaluate()` crashes after the judge calls succeed;
earlier in the log `Failed to log span ... ENDPOINT_NOT_FOUND`.
**Cause.** Two separate things, and a stale ConfigMap on top:
1. a2a-sdk emits its own OpenTelemetry spans. MLflow probes whether
   `predict_fn` is "already traced" by counting spans, sees those, and does
   not wrap it. No MLflow trace is created, so each row's trace is `None`.
2. The 3.4 client posts spans to `<tracking-uri>/v1/traces`; RHOAI serves
   MLflow under `/mlflow` but that endpoint at the root, so it was a 404.
3. `genai-eval-src` on the cluster was an older copy without the fallback.
**Fix.** `@mlflow.trace` on `predict_fn`; rewrite the host for `/v1/traces`
in the request shim (as 201 already did); re-create the ConfigMap from the
repo. Result: `GENAI_EVAL_OK native`, no logging warnings.
The LLM judge then answered "ungrounded" on every row: see A-4.

## C-2 — Feast now requires a token; the 301 loop "passed" on its own 401s

**Symptom.** 301 smoke loop prints `PLAN_OK steps=0` and still ends
`LOOP_OK`. The diagnostic record shows `HTTP Error 401: Unauthorized` for
AMF, SMF and UPF telemetry, and the agent diagnosed its own auth failure.
**Cause.** The 3.6 Feast operator renders `auth: type: kubernetes` for a
FeatureStore with no `authz` set; 3.5 rendered `no_auth`. Online-store
calls without a bearer token get 401.
**Fix.** Clients send their ServiceAccount token (`_feast_headers()` in the
301 diagnostic and validation agents and 101 `tools/lib.py`). Any
authenticated ServiceAccount is accepted; no Feast permissions are defined.
After the fix the loop plans and executes 3 steps.
**Watch for.** Smoke jobs that exit 0 with an empty plan: check `steps=`.

## M-3 — Per-plan budgets and usage: what it takes

- A `MaaSSubscription` is a plan: token budget per model, cost centre,
  organisation, priority. The key picks its plan at mint time
  (`"subscription": "<name>"`).
- The token budget is counted per caller identity within a plan, and a
  request is refused only after the budget is crossed: the request that
  crosses it still succeeds, the next one gets 429. The window is one minute.
- Usage labels are off by default. `MaasTenantConfig default-tenant` with
  `telemetry.enabled: true` creates TelemetryPolicy `maas-telemetry`; after
  that `authorized_hits` (tokens) and `limited_calls` carry `subscription`,
  `cost_center`, `organization_id` and `model`.
- The dashboard's own usage pages need the DSCI metrics stack and Perses
  (`MonitoringStackAvailable=False` on Rome). The cluster Prometheus already
  has the numbers: Observe → Metrics.
- `ExternalModel` (brokering to outside providers) exists as a CRD and was
  not tried.

## K-1 — Every model call 503 after adding a model to the plans

**Symptom.** MaaS answers 503 with an empty body, first for some requests,
then for all. Gateway access log: `503 - wasm_fail_stream`. Gateway pod log:
`Plugin kuadrant-wasm-shim failed to load`.
**Cause.** A chain of three things:
1. The Kuadrant operator (RHCL 1.4.3) runs with a 200m CPU limit. A new
   model across five plans kept it at the limit; it could not renew its
   leader lease and restarted in a loop.
2. The operator pod also serves the gateway's auth and rate-limit plugin
   (`kuadrant-operator-wasm:8082/plugin.wasm`). While it is not Ready, that
   Service has no endpoints.
3. The gateway has an autoscaler (1 to 10 pods on CPU). The config push
   scaled it up; the new pods could not fetch the plugin, and it is
   configured to fail closed. They never retry.
**Fix.** Give the operator headroom through its Subscription
(`platform-patches.sh` step 5: 2 CPU, 1 Gi), wait until it is Ready, then
`oc -n openshift-ingress rollout restart deploy/maas-default-gateway-openshift-default`.
**Do not** judge gateway pods by grepping their log for "failed to load":
healthy pods print that line too while the first fetch is in progress. Send
a request instead. (On Rome this false signal got the one healthy pod
deleted and turned a partial outage into a full one.)

## M-4 — A small model on CPU: avoid FP8 weights

Most small catalog models are FP8-quantized. vLLM on CPU crashes loading
them (`process_fp8_weight_tensor_strategy` in the traceback, pod in
CrashLoopBackOff). Pick a BF16/FP16 model. The CPU runtime is the platform
template `*-kserve-config-llm-template-cpu`; see `vllm-small-cpu.yaml`.

Granite 4.0 H Tiny works on CPU (tool calling with `--tool-call-parser=hermes`)
at about 6 tokens a second on 16 cores. Two things to expect:
- It returns tool arguments encoded twice (a JSON string that holds JSON).
  201's agent now decodes until it gets an object (`_tool_args`).
- With no `max_tokens`, its closing summary ran for two minutes. Cap output
  for CPU models.

Body-based routing: one URL (`<gateway>/v1`), model named
`publishers/<namespace>/models/<name>` (the ids `/v1/models` returns). The
short name only works on the per-model URL.

## M-2 — In-cluster HTTP listener for MaaS

Added listener `http-internal` (port 80, hostname = the gateway Service DNS
name) to `maas-default-gateway` so pods can reach MaaS without the router's
self-signed certificate. Needed by the OpenShell sandbox proxy (course 102).

## S-1 — Agent sandboxes: what 3.6 ships and what it does not

The dashboard's AI hub → Agents → Deployments lists
`sandboxes.agents.x-k8s.io`. RHOAI does not install that CRD: add the
**Red Hat build of Agent Sandbox** operator (`agent-sandbox-operator`,
channel `preview-0.9`). Sandboxes created by OpenShell then appear there as
"Sandboxed".

## S-2 — OpenShell 0.1.x needs no privileged SCC

Older guides (and Red Hat's agentic-starter-kits READMEs written for 0.0.x)
say to grant `privileged` to the sandbox service account. OpenShell 0.1.2's
own OpenShift doc says it is not required, and on Rome a sandbox started and
enforced policy with the grant removed. Do not add it.

## S-3 — Installing the OpenShell CLI without root

`install.sh` wants root to install an RPM. In a pod, download the static
build instead: `openshell-x86_64-unknown-linux-musl.tar.gz` from the release.

## S-4 — OpenClaw in the sandbox fails with an fts5 "unable to open database file"

**Symptom.** `openclaw agent --local` exits 1 on first use:
`fts5: error creating shadow table ...: unable to open database file`. A
second try then says `Session metadata unavailable (schema-missing)`.
**Cause.** SQLite picks `/var/tmp` for temp files because it looks writable
(mode 1777), but the sandbox policy does not allow writes there. The second
message is the half-created store left by the first failure.
**Fix.** `export SQLITE_TMPDIR=/tmp TMPDIR=/tmp` before running OpenClaw, and
delete `~/.openclaw/agents` if a failed run left it behind. Confirmed both
ways: a fresh state fails without the variable and works with it.

## S-5 — Giving a sandboxed agent a model key it never holds

Import a provider profile (host, port, which binaries, bearer header),
`openshell provider create --credential MAAS_API_KEY`, attach it to the
sandbox. Inside, `MAAS_API_KEY` is a placeholder; OpenShell swaps the real
key in at the boundary, only for the named binaries and host. Network rules
name the resolved binary (`/usr/local/bin/node`, not a symlink). Manifest:
`102-noc-assistant-sandboxed/deploy/ocp/openshell/04-openclaw-job.yaml`.

## T-1 — Agent templates: what the 3.6 catalog is

AI hub → Agents → Catalog (Dev Preview) lists the templates from
`red-hat-data-services/agentic-starter-kits` with their READMEs. It does not
deploy anything: you build and deploy from the repository (`make`, Helm).
The A2A LangGraph ↔ CrewAI template runs on Rome unmodified through MaaS
(`301-closed-loop-netops/template-track/`). Found on the way: its README's
`message/send` example fails against its own a2a-sdk 1.x server (use
`SendMessage`), its default deploy opens two Routes to a chat page with no
login, and with Qwen the sample question is not delegated unless it names
the specialist.

## G-6 — MCP servers run and catalogued by the platform

3.6 has three MCP pieces under AI hub → MCP servers:

| Tab | Backed by | Notes |
|---|---|---|
| Catalog | Red Hat / partner server list | browse and deploy |
| Registry | MLflow (per project) | `server.json`, access endpoints, tool list |
| Deployments | `MCPServer` CRs (`mcp.x-k8s.io/v1alpha1`) | DSC component `mcplifecycleoperator: Managed` |

What it took for 101's two servers (`genai-studio/mcp-platform.yaml`):

- `MCPServer` needs `config.port`; the operator creates Deployment and
  Service named after the CR and reports `status.address.url`. A CR cannot
  take over an existing Deployment of the same name, so the new servers are
  `noc-telemetry` / `noc-runbooks` next to the old `*-mcp` ones.
- The Registry's "Auto-discover tools" button only shows an SDK snippet.
  Tools get in through `mlflow.genai.refresh_mcp_server_version_tools`,
  which needs `pip install 'mlflow[mcp]'`; plain `mlflow` plus `mcp` fails
  with "MCP tool discovery requires the optional MCP dependencies".
- The Playground does not read the Registry: its server list is still
  ConfigMap `gen-ai-aa-mcp-servers` (G-4).
- Consumers moved to the new URLs: ConfigMap `gen-ai-aa-mcp-servers`, the
  saved agent (reconnect NOC-Telemetry on the MCP tab, then Save), and the
  102 OpenClaw config and sandbox policy. 102 re-run: OpenClaw found 3 + 1
  tools and called three of them; no key inside the sandbox.

## G-7 — MCP gateway: one URL in front of the MCP servers

Installed from `redhat-operators` (`mcp-gateway` 0.7.1, channel `preview`)
with `shared/manifests/rome/rhoai-3.6/mcp-gateway.yaml`; 101's servers are
added by `genai-studio/mcp-gateway.yaml`. What mattered on Rome:

- Give it its own Gateway (`mcp-system/mcp-gateway`, ClusterIP) instead of
  a listener on the MaaS gateway: a mistake there cannot take models down
  (lessons K-1).
- Both listeners (`mcp` for clients, `mcps` for `<server>.mcp.local`) on the
  same port, and `privateHost` set explicitly with the `openshift-default`
  class.
- The OperatorGroup must be `spec: {}`. OLM also adds Subscriptions for
  RHCL and its parts in `mcp-system`; they resolve to the already installed
  operators (CSVs show as Copied), nothing new runs.
- Registration is Ready within a minute; the broker logs
  "unable to check conflict, tool id is missing" for each tool. Harmless:
  list and call work.
- The model gateway was probed before and after: 6/6 chats 200, no key 401.
- No auth on this gateway yet (101 teaches the tool loop). An AuthPolicy on
  the `mcp` listener, like 301's, is the next step.

## A-1 — Tracing: one agent run was several unrelated traces

With only `mlflow.openai.autolog()`, each model call became its own trace;
tool calls were not traced at all, so MLflow's Tool calls, Sessions and
Quality views stayed empty. Fixed in the 101 and 201 agents: an `AGENT`
root span, a `TOOL` span per tool call, tags and a session id
(`shared/agentops/`).

## A-2 — The LLM judge is not a reliable gate; check facts in code

1. The first `trace-review` passed the judge 1,500 characters per tool
   result, so it called true KPI values "invented". Fixed: whole results.
2. With whole results, Qwen as judge still misread them on re-runs (it put
   `latency_ms: -19.9` on another KPI), argued plausibility instead of
   grounding, and cut its JSON off at 200 tokens. Each was checked against
   the trace by hand.
3. Fix: a code scorer `facts_found` (every cited id and decimal number must
   appear in a tool result). It gave the same verdict on every run and found
   the one real defect: a 201 report citing `alert-4`..`alert-6`, which no
   tool returned. The LLM `grounded` score stays, marked advisory.

## A-3 — 201 report cited alerts it was never shown an id for

Root cause: two tools named the same alerts two ways. The RAG backend gives
alerts ids by feed position (`alert-0`..`alert-6`); `get_incident` returned
the alerts without ids. The writer saw all seven, had ids for some, and
guessed the rest (correctly, but unverifiably). Fixed: `get_incident` returns
the same ids, and the agent lists any cited id that is not in its evidence
under the report ("Unverified citations"). Re-run on Rome: `facts_found` pass.

## A-4 — 302 judge said "ungrounded" on every row (E-1)

The judge prompt said "the numbers are `{{ inputs }}`", but the efficiency
and fault-rate figures come from the governed scorer, in
`outputs.actual_score`. Every verdict quoting them looked invented. Fixed:
the prompt names both sources and asks for numbers only. Labels changed
from `grounded`/`ungrounded` to `yes`/`no`: MLflow could not aggregate the
old ones ("Invalid assessment value") so the Quality tab had no pass rate.
Remaining "no" verdicts argue interpretation; the deterministic
`groundedness_numeric` passes every row and stays the gate (as in A-2).

## A-5 — The 101 image takes the newest MCP SDK

`fastmcp>=2.0` pulls the latest `mcp`, which renamed `streamablehttp_client`
to `streamable_http_client` (two return values, not three) and uses
snake_case fields (`input_schema`, `is_error`). The servers kept working;
`mcp-gateway-check` broke and now accepts both. Courses 301/302 pin
`mcp==1.28.1` and are unaffected.

## A-6 — 302 judge: an undefined bar, and one unreadable reply

1. **"Not elevated" with no number.** The judge agent's prompt said to accept
   only if `predicted_fault_rate` was "not elevated". In the sustainability
   model the fault rate is 100 minus `energy_efficiency`, so it carries no
   signal of its own, and the model gave it a meaning per call: about 32%
   was "low" in one verdict and "critically high" in the next. The
   `verdict-groundedness` grader flagged those words, so it said "no" on 5
   of 6 traces. Fixed: the prompt says what the fault rate is and to judge
   only against the thresholds given. Grader "yes" went to 4 of 8; the rest
   are grader misreads (a number "missing" that is in `actual_score`, or
   grading the decision). `groundedness_numeric` stays the gate (A-2).
2. **Confidence 0.0 in one round.** 1 of 126 judge calls came back
   unreadable to the parser, and its fallback (`revise`, confidence 0.0)
   became that round's verdict. The reply began as valid JSON; a greedy
   `{.*}` match fails when anything with a brace follows the object. Fixed:
   `json.JSONDecoder().raw_decode` from the first `{`, and one retry before
   the fallback. The eval's manual-fallback path also counted the grader's
   `yes` as a fail (it looked for the word "grounded"); fixed.

## P-6 — Single node full: 250 pods

A single-node cluster accepts 250 pods. Rome reached it on 2026-12-03 (49
pods in `redhat-ods-applications` alone): new pods stayed Pending with
"Too many pods", including a Job and an operator. Freed two by scaling the
idle A2A template demo to 0. Lasting fixes: raise `maxPods` with a
KubeletConfig (the node reboots), or stop what a lab does not need.
Rome now runs `maxPods: 1000` (applied 2026-12-03); with the default 10 pods
per core the node's own ceiling is about 875.

## C-3 — 202 re-run on 3.6: pipeline needs its Argo fix again; then all passes

- Triage, both directions, on the served model:
  `TRIAGE_OK {"clear": 4, "awaiting_approval": 2}` without a token,
  `TRIAGE_OK {"clear": 4, "escalated": 2}` with one. All six decisions came
  from the code rails: the model scores these cases near 0 or 1.0, so the
  band where the LLM decides is not reached.
- The pipeline run never started: after the 3.6 reinstall the Argo
  controller again lacked read access to `clusterworkflowtemplates`. The fix
  in 202 MANUAL step 4 is cluster-scoped and must be re-applied after a
  reinstall. With it, the run went green (9/9) on a full node, one step pod
  at a time: fraud precision 0.996, recall 0.999, ROC AUC 1.000 on 300k test
  rows, registered as `revassurance-fraud-brf` version 2.

## S-6 — `maas-keyminter` no longer has edit

It now has a Role with exactly what the key Job does (write Secrets,
restart and watch Deployments) in `agent-school` and `think-tank`. Checked:
it can still create Secrets and patch Deployments in `think-tank`, and can no
longer delete Deployments, read ConfigMaps or create pods there. In
`agent-school` every ServiceAccount still has edit through 101's
`mlflow-workspace-rbac.yaml` group binding (MLflow requires it).

## M-5 — Usage dashboard: two operators, three patches, and captureUser

What it took on Rome (all in `shared/manifests/rome/rhoai-3.6/observability.yaml`):
user-workload monitoring; the Cluster Observability Operator **and** the
Red Hat build of OpenTelemetry (the DSCInitialization stays
`MonitoringDependenciesReady=False` without the second); `spec.monitoring.metrics`
on the DSCInitialization; `observabilityDashboard: true`; Kuadrant
`observability.enable`.

Then the Usage tab loaded and showed 0 everywhere. The data was there
(`authorized_hits_total` in the data-science Prometheus), but the panels group
by `user`, and the operator-generated TelemetryPolicy had no `user` label:
`captureUser` is `false` by default in the MaaS tenant config. With
`captureUser: true` the next requests showed up (115 tokens, 7 requests, 1
user). The "user" is whoever minted the key.

Also seen: after the KubeletConfig reboot the CPU model crash-looped
(`HFValidationError ... '/mnt/models'`): its model-car sidecar restarted
before the main container. Deleting the pod fixed it.

## G-8 — AI gateway in front of MaaS: five surprises

Praxis AI (`shared/manifests/rome/rhoai-3.6/ai-gateway/`) now sits in front
of MaaS and keeps short turns on the CPU model. Wiring 101 and 201 to it
turned up these, all fixed on 2026-12-04:

- **Mixed models in one loop.** Granite sent a tool call's arguments encoded
  twice; the agent copied that into the history, and Gemma's chat template
  rejected it on the next turn (HTTP 400, and vLLM left the connection
  hanging). The 101 and 201 agents now store the arguments as they decoded
  them.
- **Model names.** The shared Secret names Qwen by its short name, which
  works only on Qwen's own MaaS URL. MaaS's shared `/v1` path needs
  `publishers/telco-aix/models/<name>`; the 101 Rome overlay sets it.
- **openai 3.x.** It depends on `httpx2`, not `httpx`, so `LLM_WIRE_LOG`
  crashed in the 101 image built on 2026-12-03 (`import httpx`). The agents
  now import `httpx2` when present.

A fourth one showed up on the first runs after the push: MaaS's own key
lookup fails now and then (one `/internal/v1/api-keys/validate` 500 with a
cancelled DNS lookup of `maas-db`, one 500 from the MaaS gateway). The route
checker first read any failure as a bad key, so 101's first pod got a 401.
It now denies only on MaaS's 401/403, retries once, and otherwise sends the
request to MaaS, which checks the key itself.

Taking a model out of MaaS has a tail: after removing `maas-default-gateway`
from small-cpu's `router.gateway.refs`, KServe kept the generated
`small-cpu-kserve-route` HTTPRoute bound to both gateways and reported the
LLMInferenceService `Ready=False` (HTTPRoutesNotReady), though the model
served fine. Deleting the KServe-owned route made KServe regenerate it with
the one remaining gateway, and Ready went back to True.

The Praxis build needs the experimental `http_callout` filter, which the
published images leave out: `ai-gateway/build.yaml` builds it in the cluster
(about 20 minutes, fat LTO).

## S-7 — A sandbox is two pods, not a sidecar

**What we found.** On OpenShell 0.1.x the Kubernetes driver creates, per
sandbox, a workload pod (`openshell.ai/boundary-role: workload`, owned by the
`Sandbox` as controller) and a supervisor pod `os-supervisor-<sandbox-id>`
(non-controller owner reference to the same `Sandbox`), plus a Service
`os-boundary-<sandbox-id>` on port 5500. NetworkPolicy
`openshell-sandbox-workloads` gives the workload pod no egress and only
supervisor ingress on 5500; `openshell-sandbox-supervisors` leaves the
supervisor's egress open. Checked on the 102 capture.
**Why not a sidecar.** OpenShell's 0.0.x sidecar option shared one network
namespace between agent and proxy, steered with nftables rules that exempted
UID 0. NetworkPolicy cannot separate two containers in one pod, so the split
moved the guard into its own network namespace.
**What binds the pair.** Not the labels (anyone who can create pods can copy
them): gateway-issued Secrets per generation, the workload pod's UID and the
supervisor's JWT. Delete the `Sandbox` and both pods go.
**Do.** Leave the supervisor NetworkPolicy alone and narrow supervisor egress
with an AdminNetworkPolicy; never add a Multus network to either pod.

## S-8 — `transparent_tcp_mapping_denied` to a `198.18.x.x` address

**Symptom.** 102's boundary log shows `DENIED /usr/local/bin/node(0) ->
198.18.0.8:80 [reason:transparent_tcp_mapping_denied]` while the turn
completes. **Cause.** The supervisor's policy DNS answers allowed hosts with
stand-in addresses from `198.18.0.0/15` that live 1 to 30 seconds; this
reason means no live mapping for that address (expired, or no rule for the
port). **Do.** Nothing, if the call succeeded on retry; otherwise check the
policy names that port. Agents should re-resolve rather than cache addresses.
Details: 102 QA, follow-up of 2026-12-07.

## S-9 — HorizontalPodAutoscaler cannot scale sandboxed agents

A `Sandbox` has no `scale` subresource (its spec is a pod template,
`operatingMode` and `shutdownTime`), and the supervisor is a bare pod. More
agents means more sandboxes, each a call to the OpenShell gateway, two pods
each. Count agents with a ResourceQuota, reap idle ones with `shutdownTime`,
and plan pods per node at two per agent (P-6). The OpenShell gateway itself
can take more than one replica only with an external PostgreSQL.

## S-10 — One ServiceAccount, many agents; SPIFFE is the way out

Both pods of every sandbox in `openshell` run as `openshell-sandbox`, and
the tools see one MaaS key per provider, so neither Kubernetes RBAC nor the
MCP gateway can tell two agents apart. OpenShell's provider token grants
(SPIFFE JWT-SVID traded for a short-lived token, injected by the supervisor)
and Red Hat's Zero Trust Workload Identity Manager (SPIRE on OpenShift, GA)
close this. Run on Rome in course 303 (S-11 to S-16). Also new since our run: OpenShell 0.1.11 has an experimental shared
supervisor Deployment (`supervisor_topology: gateway`); Rome runs 0.1.2.

## S-11 — SPIRE issues no identity: the node name is not in DNS

**Symptom.** After installing the Zero Trust Workload Identity Manager, every
pod that asks the SPIFFE Workload API gets `no identity issued`; the OIDC
discovery provider never turns Ready. **Cause.** The SPIRE agent's k8s
workload attestor calls the kubelet at `https://<node-name>:10250`. Rome's
node is named after its MAC address (`54-bf-64-90-73-fc`) and only `api` and
`*.apps` were in DNS, so the lookup failed. The agent pod is not on the host
network and searches `rome.narlabs.io` and `narlabs.io`. **Fix.** An A record
`54-bf-64-90-73-fc.rome.narlabs.io -> 172.27.201.46` in the `narlabs.io`
Route 53 zone, then restart the agent. The operator has no setting to use the
node IP instead, and patching its pods would be reverted.

## S-12 — A new pod's SVID arrives a few seconds late

The registration entry for a new pod (keyed by pod UID) reaches the SPIRE
agent about 4 seconds after the pod starts. A client that asks once at start
gets `no identity issued` and, if it does not retry, never gets one. Retry
for a minute (`303-constrained-identified/deploy/ocp/rome/90-spiffe-probe.yaml`).
OpenShell's supervisor retries on its own.

## S-13 — OpenShell 0.1.11 on OpenShift: two chart surprises

**SCC.** Chart 0.1.11 pins the gateway to `runAsUser: 1000` and `fsGroup:
1000`, which `restricted-v2` refuses ("1000 is not an allowed group"); 0.1.2
did not. Set both to `null` in values so the SCC assigns the namespace range,
as the chart's own `ci/values-openshift-scc.yaml` does; do not grant `anyuid`.
**SPIFFE.** The setting that mounts the Workload API socket is
`gatewayConfig."openshell.drivers.kubernetes".provider_spiffe_workload_api_socket_path`.
`server.providerTokenGrants.spiffe.enabled` in the same `values.yaml` is not
read by any 0.1.11 template. Values: `303-constrained-identified/deploy/ocp/rome/05-openshell-303-values.yaml`.

## S-14 — Every new governed gateway needs the Authorino TLS patch

A new Gateway with a Kuadrant AuthPolicy returned HTTP 500 for every request,
even with no token; the gateway log said `kuadrant_wasm_shim: gRPC status code
is not OK`. Rome runs Authorino's listener on TLS (see "Supersedes EA-1"), and
Kuadrant gives each new gateway a plaintext cluster. Add the same `EnvoyFilter`
as `shared/manifests/rome/rhoai-3.6/authorino-tls.yaml`, targeted at the new
gateway, and restart its pod; then no token returns 401.

## S-15 — SPIFFE client authentication in Red Hat build of Keycloak 26.6

Works with the features `client-auth-federated` and `spiffe` (the latter still
a preview), a realm identity provider of type `spiffe` with `trustDomain` and
the SPIRE federation `bundleEndpoint`, and a client with
`clientAuthenticatorType: federated-jwt` and `jwt.credential.sub` set to the
workload's SPIFFE ID. The token request uses
`client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-spiffe`.
Our JWT-SVIDs carry an `iss` claim (SPIRE's `jwtIssuer`); Keycloak 26.6.9
accepted them, so the `iss` problem reported as RHBK-3724 did not occur here.
Keycloak reads the bundle on the in-cluster service with a ConfigMap truststore
of the OpenShift service CA. Evidence: `303-constrained-identified/QA/`.

## S-16 — The shared supervisor needs SPIRE's Broker API, which the operator does not expose

OpenShell 0.1.11's experimental shared supervisor (`supervisor_topology:
gateway`) runs outside the sandboxes, so it cannot be attested as each
sandbox's pod. It asks SPIRE for SVIDs on their behalf through SPIRE's
experimental Broker API, which needs a node-local Broker listener,
`access_policy = "enforced"` and RBAC for the broker. Zero Trust Workload
Identity Manager 1.1.3 exposes none of these in its CRs, and hand-edits to
the SPIRE config it renders are reverted. 303 therefore keeps one supervisor
per sandbox, where the supervisor pod itself is attested. Revisit when the
operator exposes the Broker API.

## Open

- A from-scratch 3.6 base install has not been walked through; Rome's 3.6 is
  a reinstall over the 3.5 base. `verify.sh` passed on Rome (34 checks,
  2026-12-03, commit c3e17ac). On 2026-12-05 every state that
  `platform-patches.sh` sets was read back on Rome and found in place (DSC
  v2 components Managed, dashboard flags, gateways Programmed, Authorino
  TLS, Kuadrant CPU limit 2, plugin served, Playground stable). The script
  is written from the applied commands; it has still not been run end to
  end on a fresh cluster.
- 303: per-sandbox identity runs on Rome (S-11 to S-16, `303-constrained-identified/QA/`),
  including an OpenClaw agent turn; delegated access (`token_exchange`) is
  not run, and the shared supervisor is blocked (S-16).
- 102: the sandbox image uses community pieces (openshell-base, the openclaw
  npm package) that Red Hat does not build or scan.
- The 301 loop's plan varies between runs on the same data (3 steps one run,
  an empty "escalate" flow the next); the smoke Job does not assert on it.
