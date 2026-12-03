# RHOAI 3.6.0-ea.2 platform pack

Everything Agent School needs on top of a base RHOAI 3.6 install to run the
agentic features: Gen AI studio, MCP, MaaS, guardrails, and one model on one
GPU. Built and verified on **Rome** (single-node OpenShift 4.22, 2x RTX 4090D
48 GB). The step-by-step newcomer path is
[docs/RHOAI-3.6-Quickstart.md](../../../../docs/RHOAI-3.6-Quickstart.md); the
reasons behind each file are in
[docs/Rome-LessonsLearned-RHOAI-3.6-EA2.md](../../../../docs/Rome-LessonsLearned-RHOAI-3.6-EA2.md).

```mermaid
flowchart LR
  A[Agents / Playground] --> I[Gateway openshift-ai-inference<br/>in-cluster, no token]
  X[Laptop / external] --> M[Gateway maas-default-gateway<br/>API key + subscription]
  I --> Q[Qwen3.6-35B-A3B<br/>1 GPU]
  M --> Q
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
oc apply -f vllm-qwen36.yaml -f maas-qwen.yaml
./verify.sh                    # every line should say PASS
```

| File | What it does |
|---|---|
| `maas-gateway.yaml` | MaaS gateway and its passthrough Route (not created by RHOAI) |
| `gateways.yaml` | In-cluster inference gateway the model controller expects by name |
| `networkpolicies.yaml` | Lets the inference gateways reach the payload-processing service |
| `authorino-tls.yaml` | TLS from every gateway to Authorino, which MaaS requires |
| `platform-patches.sh` | DataScienceCluster switches, dashboard flags, ClusterIP gateways, Authorino TLS |
| `vllm-qwen36.yaml` | Model settings: 131k context, tool calling, thinking off, both gateways |
| `maas-qwen.yaml` | Publishes the model through MaaS with a subscription |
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
| In-cluster | `http://openshift-ai-inference-openshift-default.openshift-ingress.svc.cluster.local/telco-aix/redhataiqwen36-35b-a3b-fp8/v1` | none |
| MaaS | `https://maas.<cluster-domain>/telco-aix/redhataiqwen36-35b-a3b-fp8/v1` | API key |

Model name in requests: `redhataiqwen36-35b-a3b-fp8`. Thinking is off by
default; ask for it per request with
`"chat_template_kwargs": {"enable_thinking": true}`.

## Not covered here

- Base install (operators, DataScienceCluster, Kuadrant, GPU operator, MinIO,
  trust bundle): `../install-report.md` and `../README.md`. Written for 3.5.
  Rome's 3.6 is that same base with the operator reinstalled at
  `rhods-operator.3.6.0-ea.2` (`beta` channel); a from-scratch 3.6 install
  has not been walked through yet.
- Upgrading an existing 3.5 cluster: lessons-learned P-5, and remove the
  duplicate `MLFLOW_SERVER_ENABLE_JOB_EXECUTION` from the MLflow CR.
