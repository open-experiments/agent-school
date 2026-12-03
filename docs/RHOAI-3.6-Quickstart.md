# Agent School on RHOAI 3.6 — quickstart

From a base OpenShift AI 3.6 cluster to a working agent with a managed
prompt, a knowledge base, MCP tools and guardrails. About an hour, most of it
waiting for the model to load.

```mermaid
flowchart LR
  S1[1 Check the base] --> S2[2 Platform pack] --> S3[3 Model] --> S4[4 Verify] --> S5[5 Course 101]
  S5 --> J[Job track<br/>agent code in a pod]
  S5 --> P[Gen AI studio track<br/>agent built in the Playground]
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
   endpoint* and capability *Tool calling*; leave token auth off.
3. `oc apply -f vllm-qwen36.yaml -f maas-qwen.yaml`
4. Wait about five minutes for the pod to become Ready.

## 4. Verify

```bash
./verify.sh
```

Every line should say PASS. Each FAIL prints the fix.

## 5. Course 101

```bash
cd ../../../../101-noc-assistant
oc new-project agent-school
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

| Course | On RHOAI 3.6 | Notes |
|---|---|---|
| 101 NOC Assistant | **Working** — Job and Gen AI studio tracks run on Rome | this quickstart |
| 102 Sandboxed | Not tried | agent sandboxes / OpenShell not exercised yet |
| 201 RCA Investigator | Config switched to the new model, **not re-run** | `deploy/ocp/rome` |
| 202 Fraud Triage | **Not re-run** since the upgrade | serving pods are up |
| 301 Closed-Loop NetOps | **Working** — full loop smoke and the quant + qual planning drill pass on Qwen | governed scorer route and judge both exercised; see lessons C-1 for the think-tank secret |
| 302 Energy Optimizer | **Working** — one optimize episode passes on Qwen (propose, simulate, score, judge, accept) | ConfigMap renamed to `llama-stack-config-302`; the GenAI eval job was not re-run |

## If something breaks

`docs/Rome-LessonsLearned-RHOAI-3.6-EA2.md` lists every problem hit on Rome
with symptom, cause and fix. The three you are most likely to meet:

| Symptom | Entry |
|---|---|
| Playground stuck on "Creating playground", pods multiplying | G-1 |
| "Content was flagged by guardrails" on every message | G-2 |
| MaaS `/v1/models` works but chat returns 500 | P-3 |
