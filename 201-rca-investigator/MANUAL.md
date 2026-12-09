# Course 201 Execution Manual: RCA Investigator

A step-by-step guide for running the 201 Root-Cause-Analysis course on Red Hat OpenShift AI 3.6. You will deploy a retrieval (RAG) backend as a separate service, run a multi-turn investigating agent as a Job whose model calls go through the AI gateway, and grade its reports with an LLM judge, all traced in MLflow.

Every step has three parts: **Why** explains what the step is for and what it means in the architecture, **Do** gives the exact action, and **Expect** gives the success signal.

The course builds on the 101 environment. If you only want to study the result, use the "Just look at it" table.

## Just look at it (no deployment needed)

| What | Where |
|---|---|
| The whole course, replayed | Course site, 201 card, **Open interactive lab** (recorded on Rome, RHOAI 3.6) |
| RAG backend | Console, project `agent-school`, Deployment `rca-rag` |
| RCA runs with both phases traced | RHOAI dashboard, Develop & train, Experiments, workspace `agent-school`, Traces tab |
| Judge verdicts on traces | Same Traces tab; each judged trace carries an evidence-grounding assessment |
| Which model answered each call | `oc -n ai-gateway logs deploy/route-checker` |

## What you will build

Pattern 2 of the course series: the skill (the retrieval index) lives in its own Deployment (`rca-rag`), never in the agent pod, so it scales independently. The agent Job investigates an incident by calling tools against the backend and the LLM, then writes an RCA report with evidence citations. A separate judge Job scores the latest traces for evidence grounding, using the cluster's own Qwen model through MaaS.

The big ideas of 201 are **skills as services** (heavy capabilities live behind a Service boundary, not inside the agent), **routing as configuration** (the cheap tool loop and the careful report run on different models, chosen by the platform), and **evaluation as a first-class workload** (you do not trust an agent's report, you grade it, and the grades attach to the traces).

## Inner mechanics — the three loops

201 keeps 101's platform and adds one discipline: reasoning you can defend. Three loops: an **evidence backend** that builds the searchable truth, a **two-phase investigation** that uses it, and a **judgment loop** that grades the result.

### Loop 1 · Evidence backend — build the searchable truth

The investigator works the same incident data the NOC assistant watches: 101's telemetry and alerts are baked into the image at build time (the build uses the repo root as context), which is exactly what lets a judge later check the evidence. At startup the [`rca-rag` Deployment](./backend/rag_service.py) builds its retrieval index and serves it over HTTP on 8201: a **pattern-2 skill backend**, a real Service, not an in-process shim. It can scale, be re-indexed, or be swapped for a vector database without the agent changing a line.

```mermaid
flowchart LR
  DATA["incident telemetry + alerts<br/>(101's 5gprod data, baked at build)"] --> IDX["retrieval index<br/>backend/rag_service.py"]
  IDX --> SVC["rca-rag Service :8201<br/>Deployment, own identity, scalable"]
  SVC --> E1["get_incident"]
  SVC --> E2["retrieve_evidence"]
```

### Loop 2 · Investigation — two phases, two models, every claim cited

One investigation is one Job. **Phase 1** is a bounded tool-calling loop ([`agent/rca_agent.py`](./agent/rca_agent.py), capped by `RCA_MAX_TURNS`, because unbounded agent loops are a cost and safety bug) that gathers correlated evidence from `http://rca-rag:8201`. **Phase 2** writes the RCA report, and every finding must cite evidence ids like `[alert-0]` and `[amf-299]`.

The two phases have different needs: many cheap tool turns, then one careful long write-up. So the agent names a model per phase (`LLM_MODEL_SMALL` for the loop, `LLM_MODEL_LARGE` for the report) and sends every call to **one URL, the AI gateway**. Routing happens at two levels: the gateway serves short turns from the small CPU model, and MaaS honours the agent's choice for the rest, metered per model on one key and one plan.

```mermaid
flowchart LR
  TRIG["incident question"] --> P1["phase 1: investigation<br/>bounded tool loop<br/>RCA_MAX_TURNS"]
  P1 -->|"get_incident / retrieve_evidence"| SVC2["rca-rag :8201"]
  P1 --> P2["phase 2: report write-up<br/>every claim cites evidence ids"]
  P1 -->|"model calls"| GW["AI gateway<br/>(Praxis AI)"]
  P2 -->|"model calls"| GW
  GW -->|"short turn"| CPU["small-cpu"]
  GW -->|"tool loop"| GEM["MaaS · Gemma 4 (GPU 2)"]
  GW -->|"report"| QW["MaaS · Qwen 3.6 (GPU 1)"]
  P2 --> REP["cited RCA report<br/>REPORT_DIR"]
  P1 --> TRC["MLflow traces<br/>201-rca-investigator"]
  P2 --> TRC
```

### Loop 3 · Judgment — grade the grounding

Confident prose is worthless if it is not grounded, and no human reads every RCA. The [`rca-judge` Job](./eval/judge_evidence_grounding.py) pulls the latest traces from the workspace, asks the cluster's own Qwen (through MaaS, via LiteLLM's `hosted_vllm` provider, so no data leaves the cluster) whether each claim is supported by its evidence, and writes the verdicts back as **assessments attached to the traces**. Evaluation results live next to the thing they evaluate. 302 turns this into a measured suite; 301 is where agents start acting on findings.

```mermaid
flowchart LR
  TRC2["latest traces<br/>201-rca-investigator"] --> JDG["rca-judge Job<br/>eval/judge_evidence_grounding.py"]
  JDG -->|"is each claim supported?"| QW2["MaaS · Qwen 3.6"]
  JDG -->|"yes / no + rationale"| FB["assessment on each trace<br/>quality = queryable platform data"]
```

### Stage-to-code map

| Stage | Component | Where |
|---|---|---|
| Evidence base | retrieval index, built at startup | [`backend/rag_service.py`](./backend/rag_service.py), `rca-rag` Deployment + Service :8201 |
| Skill access | retrieval tools over HTTP | [`tools/retrieval_mcp.py`](./tools/retrieval_mcp.py), [`tools/lib.py`](./tools/lib.py) |
| Investigation | two-phase bounded loop, one run = one Job | [`agent/rca_agent.py`](./agent/rca_agent.py), [`deploy/ocp/rome/job-rca-routed.yaml`](./deploy/ocp/rome/job-rca-routed.yaml) |
| Reasoning | AI gateway in front of MaaS (small-cpu, Gemma 4, Qwen 3.6) | `LLM_BASE_URL` in the Job; key from the `llm-credentials` Secret |
| Report | cited RCA artifact | `REPORT_DIR` (emptyDir; see [`reports/`](./reports/) for QA examples) |
| Score control | both phases traced | MLflow traces, experiment `201-rca-investigator` |
| Judgment | evidence-grounding judge, verdicts as trace assessments | [`eval/judge_evidence_grounding.py`](./eval/judge_evidence_grounding.py), [`deploy/ocp/rome/job-judge.yaml`](./deploy/ocp/rome/job-judge.yaml) |

## Prerequisites (verify before you start)

1. Everything from the [101 manual](../101-noc-assistant/MANUAL.md)'s prerequisites: RHOAI 3.6 with MaaS, the three models Ready in `telco-aix`, the AI gateway in `ai-gateway`, managed MLflow, internal image registry.
2. Project `agent-school` exists with the `llm-credentials` Secret (minted by `shared/manifests/rome/rhoai-3.6/maas-keys.yaml`) and the `mlflow-tracking` ConfigMap (101 manual, Steps 1 and 2).

## Step 1: Base workload (backend + build + identity)

**Why:** this step separates the agent from its skill, which is the whole pattern. The **`rca-rag` Deployment** owns the retrieval index and serves it over HTTP on 8201. The **ServiceAccount** gives the RCA agent its own identity, distinct from 101's agent, because per-agent identity is what makes per-agent governance possible. The **build** uses the repo root as context (unlike 101) because the image bakes in 101's telemetry data: the investigator works the same incident data the NOC assistant watches, which is what lets a judge check its evidence later. The RBAC file passes this identity through MLflow's workspace auth.

**Do:**

```
oc apply -k 201-rca-investigator/deploy/ocp/rome
oc start-build rca-investigator -n agent-school --follow
```

**Expect:** the build ends with `Push successful` in a few minutes; then the `rca-rag` pod goes Running and Ready (it serves `/healthz` on port 8201), and the Service `rca-rag` exposes port 8201. Since course 304 (December 7, after this lab's replay was captured), `/healthz` also reports `"manifest": true`: the image carries `corpus-manifest.json`, hashes of the reviewed records, and the service indexes nothing outside it (`CORPUS_MANIFEST`, added after course 304's planted-records attack).

## Step 2: Run an investigation through the AI gateway

**Why:** same discipline as 101 (one investigation = one Job), but now a **two-phase** agent with a model per phase. The Job sends every model call to the AI gateway and names Gemma 4 for the tool loop and Qwen 3.6 for the report; the gateway may downgrade a short turn to the CPU model. Cost and quality become a configuration decision, visible in one log. The report cites evidence ids for every claim on purpose: uncited claims are exactly what the judge in Step 3 exists to catch.

**Do:**

```
oc create -f 201-rca-investigator/deploy/ocp/rome/job-rca-routed.yaml
oc logs -f job/<rca-routed-run-...> -n agent-school
oc -n ai-gateway logs deploy/route-checker --tail=5
```

**Expect:** the Job completes in under a minute. Its log shows `phase-1 investigate with ...gemma4...`, tool calls to `get_incident` and `retrieve_evidence`, then `phase-2 write report with ...qwen36...` and an RCA whose findings cite ids like `[alert-0]` and `[amf-299]`. The wire-log lines show who answered: the first turn comes back from `small-cpu`, the rest of the loop from Gemma, the report from Qwen. Both phases land as **traces** in the `201-rca-investigator` experiment (Experiments, Traces tab).

The report also lands in `REPORT_DIR` (an emptyDir; mount a PVC if you want reports to outlive the pod). `deploy/ocp/job-rca.yaml` is the gateway-free variant for other clusters: one model for both phases, straight from `llm-credentials`.

## Step 3: Judge the evidence grounding

**Why:** the judge is another workload: it pulls the latest traces from MLflow, asks the cluster's own Qwen whether each claim is supported by the evidence, and writes its verdicts back as **assessments attached to the traces**. Quality becomes queryable platform data, not a spreadsheet. It runs client-side as a Job, which keeps the evaluator under the same identity and governance as the agent it grades.

**Do:**

```
oc create configmap rca-eval-src -n agent-school \
  --from-file=judge_evidence_grounding.py=201-rca-investigator/eval/judge_evidence_grounding.py
oc apply -f 201-rca-investigator/deploy/ocp/rome/job-judge.yaml
oc logs -f job/rca-judge -n agent-school
```

**Expect:** Job `rca-judge` completes in 2 to 3 minutes (most of it is `pip install`) and its log ends with `logged feedback for 3 traces`. Each trace gets `yes` or `no` with a rationale; your Step 2 run should get `yes`. A `no` names the claim that failed. On Rome one older report was flagged for calling a latency change a 19.9% increase when the cited evidence `[alert-2]` records -19.9%, the kind of slip a human reviewer skims past.

The judge reads the question from the trace's root span and the evidence from its **tool spans**. Hand it only the question and it grades every cited number as invented: a verdict is only as good as the context you give the judge, so read the rationale before you trust the score.

## Troubleshooting

- `rca-rag` CrashLoop or never Ready: check the build completed and the image exists in the ImageStream; the readiness probe needs `/healthz` to answer on 8201.
- Model calls return 401 or 403: the MaaS key in `llm-credentials` is missing or revoked; re-mint it with `maas-keys.yaml`. The gateway denies a call only when MaaS rejects the key.
- Model calls return 404: the model id must be the full MaaS id, `publishers/telco-aix/models/<name>`.
- Judge job cannot list traces: the judge runs under the `rca-investigator` SA on purpose; it needs `mlflow-rbac.yaml` from Step 1 (MLflow authorizes with a SubjectAccessReview on the workspace).
- Any build stuck in `New`: internal registry not configured; see the 101 manual.

## Cleanup

Delete the run and judge Jobs (or wait for TTL): `oc delete job -l app.kubernetes.io/name=rca-investigator -n agent-school; oc delete job rca-judge -n agent-school`. `rca-rag` keeps serving; scale it to zero if you want the project quiet.
