# Agent School on RHOAI 3.6 — quickstart

From a base OpenShift AI 3.6 cluster to a working agent with a managed
prompt, a knowledge base, MCP tools and guardrails. About an hour, most of it
waiting for the model to load.

```mermaid
flowchart LR
  S1[1 Check the base] --> S2[2 Platform pack] --> S3[3 Model] --> S4[4 API keys] --> S5[5 Verify] --> S6[6 Course 101]
  S6 --> J[Job track<br/>agent code in a pod]
  S6 --> P[Gen AI studio track<br/>agent built in the Playground]
```

## What you need

| Need | Detail |
|---|---|
| OpenShift | 4.22+, cluster-admin, `oc` logged in |
| OpenShift AI | 3.6.0-ea.2 (`beta` channel), DataScienceCluster Ready |
| Also installed | cert-manager, Service Mesh 3, Kuadrant (RHCL), NVIDIA GPU operator, internal image registry |
| GPU | one card with 48 GB for the reference model (smaller card: pick a smaller catalog model and edit `vllm-qwen36.yaml`) |
| This repo | cloned on the machine where you run `oc` |

The base install is described in `shared/manifests/rome/install-report.md`.

## 1. Check the base

```bash
oc get datasciencecluster default-dsc -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}{"\n"}'   # True
oc get nodes -o jsonpath='{.items[*].status.allocatable.nvidia\.com/gpu}{"\n"}'                              # 1 or more
```

## 2. Platform pack

```bash
cd shared/manifests/rome/rhoai-3.6
D=$(oc get ingresses.config/cluster -o jsonpath='{.spec.domain}')
sed "s/CLUSTER_DOMAIN/$D/g" maas-gateway.yaml | oc apply -f -
oc apply -f gateways.yaml -f networkpolicies.yaml -f authorino-tls.yaml
./platform-patches.sh
```

Reload the OpenShift AI dashboard. The left menu now shows **Gen AI studio**
(Playground, AI asset endpoints, API keys, Prompts) and **AI hub → Agents /
MCP servers**.

## 3. Model

1. `oc new-project telco-aix` (or your own; see "Values to change" in the pack README).
2. Dashboard → AI hub → Models → Catalog → **Qwen3.6-35B-A3B-FP8** → Deploy
   into that project with a one-GPU hardware profile. Tick *AI asset
   endpoint* and capability *Tool calling*.
3. `oc apply -f vllm-qwen36.yaml -f maas-qwen.yaml`
4. Wait about five minutes for the pod to become Ready.

## 4. API keys

Every caller reaches the model through Models-as-a-Service with its own API
key, on a plan with its own token budget. One Job mints the keys and stores
them in Secrets, so no key is ever copied by hand.

```bash
oc new-project agent-school; oc new-project think-tank
oc apply -f maas-plans.yaml -f maas-keys.yaml
oc -n agent-school logs -f job/maas-mint-keys      # five lines ending in 200
```

```mermaid
flowchart LR
  J[Job maas-mint-keys] -->|asks for a key| M[MaaS]
  J -->|writes| S[Secret llm-credentials]
  S --> A[Agent pod] -->|Bearer key| M --> Q[Qwen3.6]
```

To watch the gateway limit one consumer while another keeps working, and to
see tokens per plan, read "The gateway as inference broker" in the pack
README.

## 5. Verify

```bash
./verify.sh
```

Every line should say PASS. Each FAIL prints the fix.

## 6. Course 101

```bash
cd ../../../../101-noc-assistant
oc project agent-school
oc apply -k deploy/ocp/rome
oc start-build noc-assistant --follow
```

**Job track** — the agent loop as code:

```bash
oc create -f deploy/ocp/job-ask.yaml
oc logs -f job/$(oc get jobs -o name | grep noc-ask | tail -1 | cut -d/ -f2)
```

You should see `[trace] tool-call get_active_alerts ...` lines and a final
answer with findings and next actions.

**Gen AI studio track** — the same assistant with no agent code:
follow [deploy/ocp/rome/genai-studio/README.md](../101-noc-assistant/deploy/ocp/rome/genai-studio/README.md)
(7 steps). When you click *Add to playground*, watch the pods: if
`lsd-genai-playground-*` pods multiply, run
`shared/manifests/rome/rhoai-3.6/fix-playground-ca-loop.sh agent-school`.

Then check both tracks:

```bash
COURSE_NS=agent-school ../shared/manifests/rome/rhoai-3.6/verify.sh
```

## Where each course stands on 3.6

Courses 101 to 302 were re-run on Rome with token auth on and every caller
using its own MaaS key (2026-12-03); 303, 304 and 401 first ran there on
2026-12-07.

| Course | On RHOAI 3.6 | Notes |
|---|---|---|
| 101 NOC Assistant | **Working** — Job and Gen AI studio tracks run on Rome; MCP servers run as platform `MCPServer`s, are listed in the MCP registry (`genai-studio/mcp-platform.yaml`) and sit behind one MCP gateway URL (`genai-studio/mcp-gateway.yaml`) | this quickstart |
| 102 Sandboxed | **Working** — OpenClaw answers the NOC question inside an OpenShell sandbox, through MaaS, with a key it never holds; four denial labs captured | community sandbox image; see `102-noc-assistant-sandboxed/QA/` |
| 201 RCA Investigator | **Working** — RCA Job produces an evidence-cited report; the LLM-judge Job logs verdicts on the traces; `job-rca-routed.yaml` calls the AI gateway: short turns run on a CPU model, the rest go through MaaS to Gemma 4 (investigation) and Qwen (report) | judge needs ConfigMap `rca-eval-src` (header of `job-judge.yaml`) |
| 202 Fraud Triage | **Working** — pipeline trains and registers the model; triage gate proven both ways on 3.6 (parks without a token, resumes with one) | all 6 decisions came from the policy rail, so the LLM path was not exercised; pipeline green on 3.6 after re-applying its Argo RBAC fix (lessons C-3) |
| 301 Closed-Loop NetOps | **Working** (plus `template-track/`: the Red Hat A2A agent template running unmodified through the gateway) — full loop smoke and the quant + qual planning drill pass on Qwen | governed scorer route and judge both exercised; see lessons C-1 for the think-tank secret |
| AgentOps (all courses) | **Working** — one trace per agent run (101, 201) and a review Job that scores traces into MLflow's Quality tab | `shared/agentops/` |
| 302 Energy Optimizer | **Working** — one optimize episode passes on Qwen (propose, simulate, score, judge, accept) | ConfigMap renamed to `llama-stack-config-302`; GenAI eval Job runs natively (lessons E-1); LLM judge fixed (lessons A-4) |
| 303 Constrained and Identified | **Working** (2026-12-07) — a SPIFFE ID per OpenShell sandbox from ZTWIM 1.1.3, traded at Keycloak 26.6 for a token; the tools gateway answers 200 for sandbox-a and 403 for its twin; revocation took 50 s | OpenShell 0.1.11 in its own namespace; see `303-constrained-identified/MANUAL.md` |
| 304 Agent SecOps | **Working** (2026-12-07) — four attacks on 301, 201, 303 and 401, each measured as shipped and mitigated; the three fixes are on in Rome's deployments | drill Jobs only; see `304-agent-secops/MANUAL.md` |
| 401 Skilled and Governed | **Module 1 working** (2026-12-07) — two 5G-core skills in an OpenShell sandbox; with them the agent follows one procedure and cites evidence | 102's gateway and image; see `401-skilled-governed/MANUAL.md` |

## If something breaks

`docs/Rome-LessonsLearned-RHOAI-3.6-EA2.md` lists every problem hit on Rome
with symptom, cause and fix. The three you are most likely to meet:

| Symptom | Entry |
|---|---|
| Playground stuck on "Creating playground", pods multiplying | G-1 |
| "Content was flagged by guardrails" on every message | G-2 |
| Flagged on a normal answer, part-way through | G-5 |
| 301 loop passes with `steps=0` | C-2 |
| MaaS `/v1/models` works but chat returns 500 | P-3 |
| An agent gets 401 from the model | M-1: run `maas-keys.yaml`, then restart the pod |
