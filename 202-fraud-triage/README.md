# 202 · Fraud Triage

> **Build status: complete — all three stages live on Rome.**
> `fraud-brf-training` runs green on RHOAI Data Science Pipelines,
> registers `revassurance-fraud-brf`, the registered version serves on
> KServe as `fraud-detector`, and the LangGraph triage agent consumes
> it live — approval gate proven in both directions, every case
> audited (evidence below).

A decision agent that consumes a trained fraud model as a tool, gathers
billing context, and routes each case to clear, hold, or escalate, with a
human-approval gate on the escalate path. The model scores; the agent
reasons; the human approves.

**Source experiment:** [revenueassurance](https://github.com/open-experiments/Telco-AIX/tree/main/revenueassurance)
(Balanced Random Forest and Transformer fraud models with the telecom
billing dataset published on Hugging Face).

**Harness:** LangGraph; its `interrupt()` is the cleanest way to teach the
human-approval pattern.

## Walkthrough video

A narrated walkthrough (3:03) — the problem, then the step-by-step agentic
solution over the live RHOAI portal on our reference cluster Rome, on Red Hat OpenShift AI 3.6.
Click the poster to play or download:

[![202 · Fraud Triage — narrated walkthrough](./images/walkthrough-poster.png)](./images/202-fraud-triage.mp4)

## Architecture

![202 Fraud Triage architecture](./images/architecture.png)

The zones separate what the pod is from what it uses. The agent pod
carries only the LangGraph state machine — score, context, decide, the
approval gate, the audit writer. Everything with weight lives in the
cluster: the fraud model served on KServe, the Feast billing features,
MLflow holding the training lineage and the per-case audit. The two
things that must stay outside the cluster stay outside: the published
dataset and the human approver — escalations leave the machine and come
back only with a person's decision.

This course is the agentification of the manual
[revenueassurance](https://github.com/open-experiments/Telco-AIX/tree/main/revenueassurance)
notebook flow: the data pipeline (billing dataset → Balanced Random
Forest training → registered version → KServe) is the same platform
pattern course 101 already proved live on Rome, applied to the
[fenar/datasets](https://huggingface.co/fenar/datasets) revenue-assurance
billing records.

## The model pipeline, live on Rome

What the notebooks did cell by cell now runs as a Data Science Pipeline
(`pipeline/`): load 1,000,000 billing records from
[fenar/revenue_assurance](https://huggingface.co/datasets/fenar/revenue_assurance)
(1.7% fraud) → preprocess → train the Balanced Random Forest → evaluate →
register. Live captures from Rome, not mockups:

![Pipeline run](./images/rhoai/pipeline-run.png)

The register stage lands the run in MLflow with full lineage — fraud-class
precision 0.996 / recall 0.999 / F1 0.998 / ROC-AUC ~1.0 on the
300,000-row held-out split — and registers `revassurance-fraud-brf` v1,
the version the agent's score node will consume from KServe:

![Pipeline MLflow run](./images/rhoai/pipeline-mlflow-run.png)

The registered version is promoted into the shared cluster registry
(**AI hub → Models → Registry**, `rome-registry`) with lineage
properties pointing back at the MLflow run and the pipeline that made
it — one catalog for every model on Rome, GenAI and classic ML alike:

![Registry promotion](./images/rhoai/registry-promotion.png)

## The registered model, served

Stage 2 is live: `revassurance-fraud-brf` v1 serves on KServe as
`fraud-detector` — **AI hub → Models → Deployments**. KServe pulls from
object storage, not MLflow, so a one-shot Job
([deploy/ocp/rome/job-stage-model.yaml](./deploy/ocp/rome/job-stage-model.yaml))
bridges the two: it downloads the registered version through the
workspace-scoped tracking server (same header/token shims as every
other Rome workload) and lands the artifact tree in the cluster MinIO.
A custom MLServer ServingRuntime — stock UBI9 Python, pip-at-startup,
so a new cluster has no custom image to mirror — loads the MLflow pyfunc and
speaks the V2 inference protocol
([deploy/ocp/rome/serving.yaml](./deploy/ocp/rome/serving.yaml)):

![Model deployment](./images/rhoai/model-deployment.png)

Proof over promise — the smoke Job
([job-infer-smoke.yaml](./deploy/ocp/rome/job-infer-smoke.yaml)) POSTs
five real dataset rows to the live endpoint and prints the served
verdicts next to the truth:

```text
true_fraud_labels: [0, 0, 0, 0, 0]
fraud_probability: [0.0, 0.0, 0.0, 0.0, 0.01]
fraud_flag:        [0, 0, 0, 0, 0]
```

EA2 findings from getting here — MLServer's parallel-worker event-loop
crash (`MLSERVER_PARALLEL_WORKERS=0` is the fix), the headless
predictor Service needing an explicit `:8080`, the
`opendatahub.io/template-*` annotations the Deployments tab wants —
are documented in [serving.yaml](./deploy/ocp/rome/serving.yaml)'s
header.

Pipeline source, compiled IR, the in-cluster import Job, and the RHOAI
3.5 EA2 operational findings (kube-rbac-proxy access path, the task-level
MLflow plugin defect and its supported opt-out, workspace-scoped artifact
uploads) are documented in [pipeline/](./pipeline/) and
[deploy/ocp/rome](./deploy/ocp/rome).

## Solution flow

1. **score**: the graph's first node calls the fraud model as a tool. The
   revenueassurance model is served on KServe (pattern 2); the agent never
   embeds it.
2. **context**: for non-trivial scores, the agent pulls the customer's
   billing records to ground the decision.
3. **decide**: clear and hold cases complete autonomously with a case note.
4. **approval gate**: the escalate path hits `interrupt()`; the graph
   checkpoints, pauses, and resumes only when a human approves. This is the
   pattern our blueprint's Maturity section lists as an open product item,
   implemented at the harness level today.
5. Every outcome writes an externalized audit record: model score, context
   gathered, decision, and approver identity.

## The agent, live on Rome

The LangGraph triage agent ([agent/](./agent/)) is the course's final
stage, and it runs on the cluster. Its graph is exactly the solution
flow above — score → context → decide → gate → audit — with the
decision discipline the whole series teaches: the served model gives
the number, the LLM reasons only inside the band, and the rails are
code. A case at or above the escalate floor (0.60) escalates no matter
what; at or below the clear ceiling (0.10) it may clear; in between,
the cluster's own LLM chooses hold vs escalate from the score and the
billing context — and it may never clear.

The human-approval gate is LangGraph's `interrupt()`, not a prompt:
the graph checkpoints mid-case and resumes only with a person's
decision. Both directions are proven live, mirroring 301's negative
test. Run one (no approve token): the served model cleared the four
legitimate cases at probability 0.0 and escalated both true-fraud
cases at 1.0 — and both escalations **parked**,
`TRIAGE_OK {"clear": 4, "awaiting_approval": 2}`. Run two (approval
supplied): the gate resumed with the approver's identity and the same
cases completed as escalated, `TRIAGE_OK {"clear": 4, "escalated": 2}`.

Every case is an audit run in the `revassurance-fraud` experiment —
the same experiment that trained the model now holds the decisions it
powers:

![Triage case audits](./images/rhoai/triage-cases.png)

Open one and the decision is reconstructable from platform data alone:
the fraud probability as a metric; decision, outcome, decided-by,
approval-required, and the approver's identity as parameters; the full
case record as an artifact:

![Triage case detail](./images/rhoai/triage-case-detail.png)

Offline first, like every course: `python3 agent/triage_agent.py
--offline` replays six real dataset rows (four legit, two fraud)
through the full graph with a clearly-labeled stub scorer, exercising
both gate arms with no cluster and no endpoints. The `QA/` pack
carries the deterministic log and the live-run results.

## Blueprint mapping

| Blueprint component | Here |
|---------------------|------|
| Harness | LangGraph state machine in the pod |
| Skill backend (pattern 2) | fraud model on KServe (live: `fraud-detector` InferenceService) |
| Data/model pipeline | RHOAI Data Science Pipelines: dataset → BRF → registered version (live) |
| Feature store | Feast billing features — training offline, case context online (planned) |
| Model lifecycle | MLflow Experiments → registered fraud-model versions → KServe |
| Human-in-the-loop | LangGraph interrupt + checkpoint |
| Ephemeral sessions | graph state checkpointed externally |
| Audit | case record per decision (+ graph-node traces in MLflow) |

## What it teaches

1. Classic ML as an agent tool: the score is an input to reasoning, never
   the decision itself on high-risk paths.
2. Human approval as a first-class graph state, not a bolt-on.
3. Audit records that make every decision reconstructable.
4. The pipeline as the model's factory: repeatable, per-stage observable,
   registering versions — not a notebook artifact someone once uploaded.

## Status

**Complete — all three stages live on Rome.** The repeatable pipeline
(`fraud-brf-training`) trains and registers `revassurance-fraud-brf`
with full lineage; the registry promotion to `rome-registry` governs
the handoff; the promoted version serves on KServe as `fraud-detector`
(custom MLServer runtime, proven with a live V2 smoke test); and the
LangGraph triage agent consumes it live as a tool — approval gate
(`interrupt()`) proven in both directions on the cluster (escalations
park without a human, resume with the approver's identity), every case
audited as a run in `revassurance-fraud` with the full case record
attached. Offline mode replays the whole graph with no endpoints. The
`QA/` pack carries deterministic and live evidence. The Feast online
billing store for case context remains the one planned item, stated as
such in the blueprint table. No mockups.
