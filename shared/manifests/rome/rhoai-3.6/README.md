# RHOAI 3.6.0-ea.2 platform pack

Everything Agent School needs on top of a base RHOAI 3.6 install to run the
agentic features: Gen AI studio, MCP, MaaS, guardrails, two GPU models, a
small CPU model, and the AI gateway (AIGW) in front of them. Built and verified on **Rome** (single-node OpenShift 4.22, 2x RTX 4090D
48 GB). The step-by-step newcomer path is
[docs/RHOAI-3.6-Quickstart.md](../../../../docs/RHOAI-3.6-Quickstart.md); the
reasons behind each file are in
[docs/Rome-LessonsLearned-RHOAI-3.6-EA2.md](../../../../docs/Rome-LessonsLearned-RHOAI-3.6-EA2.md).

```mermaid
flowchart LR
  K[maas-keys.yaml<br/>one API key per consumer] -. Secret .-> A & R
  A[Agents / Playground / Llama Stack] --> M[Gateway maas-default-gateway<br/>API key + subscription + rate limit]
  R[Agents 101, 201] --> W[AI gateway, Praxis AI<br/>short turns to CPU]
  W -- simple request --> C[small-cpu<br/>Granite 4.0 H Tiny, CPU]
  W -- the rest, same key --> M
  X[Laptop / external] --> M
  M --> Q[Qwen3.6-35B-A3B<br/>GPU 1, token auth on]
  M --> E[Gemma 4 26B<br/>GPU 2]
  I[Gateway openshift-ai-inference<br/>Kubernetes tokens only] --> Q
  I -. authz .-> AU[Authorino, TLS on]
  M -. authz .-> AU
  N[netops-gateway, course 301] -. authz .-> AU
```

## Apply, in this order

```bash
cd shared/manifests/rome/rhoai-3.6
D=$(oc get ingresses.config/cluster -o jsonpath='{.spec.domain}')
sed "s/CLUSTER_DOMAIN/$D/g" maas-gateway.yaml | oc apply -f -     # skip if it exists
oc apply -f gateways.yaml -f networkpolicies.yaml -f authorino-tls.yaml
./platform-patches.sh          # DSC switches, dashboard flags, gateway type, Authorino TLS
# deploy Qwen3.6-35B-A3B-FP8 from AI hub -> Models -> Catalog into project telco-aix, then:
oc apply -f vllm-qwen36.yaml -f vllm-gemma4.yaml -f maas-qwen.yaml
oc apply -f maas-plans.yaml -f maas-keys.yaml   # plans, then one API key per consumer into Secrets
                               # (needs projects agent-school, think-tank)
oc apply -f vllm-small-cpu.yaml                 # the CPU model behind the AI gateway
(cd ai-gateway && oc apply -k . && oc apply -f small-cpu-netpol.yaml)   # AIGW, see its README
./verify.sh                    # every line should say PASS
```

| File | What it does |
|---|---|
| `maas-gateway.yaml` | MaaS gateway and its passthrough Route (not created by RHOAI) |
| `gateways.yaml` | In-cluster inference gateway the model controller expects by name |
| `networkpolicies.yaml` | Lets the inference gateways reach the payload-processing service |
| `authorino-tls.yaml` | TLS from every gateway to Authorino, which MaaS requires |
| `platform-patches.sh` | DataScienceCluster switches, dashboard flags, ClusterIP gateways, Authorino TLS |
| `vllm-qwen36.yaml` | Qwen 3.6 on GPU 1: 131k context, tool calling, thinking off, both gateways |
| `vllm-gemma4.yaml` | Gemma 4 26B (FP8) on GPU 2: 131k context, tool calling |
| `vllm-small-cpu.yaml` | A small model on CPU (Granite 4.0 H Tiny), reached only through the AI gateway |
| `maas-qwen.yaml` | Publishes Qwen and Gemma through MaaS with a subscription |
| `ai-gateway/` | The AI gateway (Praxis AI) in front of MaaS: short turns to CPU, the rest to MaaS ([README](ai-gateway/README.md)) |
| `maas-plans.yaml` | One plan per kind of consumer: token budget, cost centre, usage labels |
| `maas-keys.yaml` | Mints one MaaS API key per consumer, on its plan, into a Secret; rotates and revokes on re-run |
| `maas-broker-demo.yaml` | Shows a small plan hitting 429 while another plan keeps working |
| `mcp-gateway.yaml` | MCP gateway (tech preview): one in-cluster MCP URL in front of many MCP servers; apply twice (see header) |
| `observability.yaml` | Usage dashboard for MaaS: user-workload monitoring, two operators, three patches in its header |
| `verify.sh` | Read-only health check of all of the above (plus course 101 with `COURSE_NS=`) |
| `test-maas.sh` | Calls the MaaS endpoint with your API key |
| `fix-playground-ca-loop.sh` | Stops the Playground restart loop (lessons-learned G-1) |

## Values to change on your cluster

| Value | Default here | Where |
|---|---|---|
| Model project | `telco-aix` | `vllm-qwen36.yaml`, `maas-qwen.yaml`, course `llm-credentials`; `MODEL_NS=` for the scripts |
| Hardware profile | `nvidia-rtx-4090d` | annotation in `vllm-qwen36.yaml` (create yours in Settings → Hardware profiles) |
| GPU memory | 48 GB card | `--max-model-len` and `--gpu-memory-utilization` in `vllm-qwen36.yaml`; a 24 GB card cannot hold this model |
| No LoadBalancer | assumed (SNO) | `NO_LOADBALANCER=false ./platform-patches.sh` if you have one |
| Rate limit | 500,000 tokens/min | `maas-qwen.yaml` |

## Endpoints

| Use | URL | Auth |
|---|---|---|
| In-cluster | `http://maas-default-gateway-openshift-default.openshift-ingress.svc.cluster.local/telco-aix/redhataiqwen36-35b-a3b-fp8/v1` | MaaS API key |
| Outside | `https://maas.<cluster-domain>/telco-aix/redhataiqwen36-35b-a3b-fp8/v1` | MaaS API key |
| MCP tools (in-cluster) | `http://mcp-gateway-openshift-default.mcp-system.svc.cluster.local:8080/mcp` | none yet |

No key, no answer: 401 without a key, 403 with an unknown one. Pods read
their key from a Secret written by `maas-keys.yaml`; nobody copies keys by
hand. The older `openshift-ai-inference` gateway still exists (the model
controller needs it) but only accepts Kubernetes tokens.

Model name in requests: `redhataiqwen36-35b-a3b-fp8`. Thinking is off by
default; ask for it per request with
`"chat_template_kwargs": {"enable_thinking": true}`.

## The gateway as inference broker

Two GPU models (Qwen on GPU 1, Gemma 4 on GPU 2), a small CPU model, many
consumers, one URL.
MaaS decides who gets in, which model serves the request, how much each
consumer may use, and records who used what. In front of it, the AI gateway
([ai-gateway/](ai-gateway/README.md)) keeps short turns on a CPU model and
sends the rest on to MaaS: two levels of control on one traffic path.

```mermaid
flowchart LR
  R[Course agents<br/>101 201] -- key --> W[AI gateway, Praxis AI<br/>short turns stay on CPU]
  W -- simple request --> C[small-cpu<br/>Granite 4.0 H Tiny, CPU]
  W -- the rest, same key --> P1
  A[Course agents<br/>202 301] -- key --> P1[Plan agents-standard<br/>300k tokens/min]
  T[Think-tank<br/>other trust domain] -- key --> P2[Plan external-limited<br/>60k tokens/min]
  S[Llama Stack, Playground] -- key --> P3[Plan platform-services<br/>200k tokens/min]
  D[Demo] -- key --> P4[Plan demo-throttled<br/>1k tokens/min]
  P1 & P2 & P3 & P4 --> G[MaaS<br/>auth, route, limit, meter]
  G -- model: ...qwen36... --> Q[Qwen3.6, GPU 1]
  G -- model: ...gemma4... --> E[Gemma 4, GPU 2]
  G -. tokens per plan .-> M[(Prometheus)]
```

| Plan | Budget | Cost centre | Consumers |
|---|---|---|---|
| `agents-standard` | 300,000 tokens/min | `course-agents` | courses 101, 201, 202, 301 |
| `external-limited` | 60,000 tokens/min | `external-reasoning` | 301 think-tank |
| `platform-services` | 200,000 tokens/min | `platform-services` | Llama Stack, Playground |
| `demo-throttled` | 1,000 tokens/min | `demo` | `maas-broker-demo.yaml` |
| `qwen-homelab` | 500,000 tokens/min | none | keys people create in Gen AI studio |

**See it limit.** `oc apply -f maas-broker-demo.yaml`, then read the Job log:

```text
plan demo-throttled (1,000 tokens/min):
  request 8 -> HTTP 200  tokens 129  running total 1072
  request 9 -> HTTP 429  tokens 0  running total 1072
plan agents-standard (300,000 tokens/min), same second, same model:
  request -> HTTP 200  tokens 109
```

**One URL, two GPU models.** Send every request to
`http://maas-default-gateway-openshift-default.openshift-ingress.svc.cluster.local/v1`
(outside the cluster: `https://maas.<cluster-domain>/v1`) and name the model
in the body; MaaS routes on it:

| `model` | Served by |
|---|---|
| `publishers/telco-aix/models/redhataiqwen36-35b-a3b-fp8` | Qwen3.6 on the GPU |
| `publishers/telco-aix/models/gemma4-26b-a4b-it-fp8` | Gemma 4 on the second GPU |

Courses 101 and 201 call the AI gateway instead
(`http://praxis.ai-gateway.svc.cluster.local:8080/v1`, same key, same model
names): `201-rca-investigator/deploy/ocp/rome/job-rca-routed.yaml` investigates
with Gemma and writes the report with Qwen, and the AI gateway serves its first,
short turn from the CPU model. The older per-model URLs (`.../telco-aix/<model>/v1`) still work.

**See who used what.** AI hub → Observe & monitor → Dashboard → **Usage**
(after `observability.yaml`): tokens, requests and 429s per user, plan and
model.

![MaaS usage dashboard](images/maas-usage-dashboard.jpg)

"User" is the identity that minted the key. All agent keys here are minted
by one ServiceAccount, so they show as one user; filter by plan
(Subscription) to tell consumers apart.

Without the dashboard, the same numbers in OpenShift console → Observe → Metrics:

```promql
sum by (subscription, model) (authorized_hits{subscription!=""})   # tokens per plan and model
sum by (subscription) (limited_calls{subscription!=""})                  # requests refused (429)
```

Budgets are counted per caller identity inside a plan. All keys here are
minted by one ServiceAccount, so keys on the same plan share that plan's
budget; give a consumer its own plan when it needs its own budget.

## Not covered here

- Base install (operators, DataScienceCluster, Kuadrant, GPU operator, MinIO,
  trust bundle): `../install-report.md` and `../README.md`. Written for 3.5.
  Rome's 3.6 is that same base with the operator reinstalled at
  `rhods-operator.3.6.0-ea.2` (`beta` channel); a from-scratch 3.6 install
  has not been walked through yet.
- Upgrading an existing 3.5 cluster: lessons-learned P-5, and remove the
  duplicate `MLFLOW_SERVER_ENABLE_JOB_EXECUTION` from the MLflow CR.
