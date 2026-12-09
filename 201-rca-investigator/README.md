# 201 · RCA Investigator

> **QA status:** working. RAG backend (4,330 real documents), offline
> episode, and a live two-phase run against RHOAI MaaS (Qwen3.6-35B-A3B)
> all pass; the live run produced a fully cited RCA report. Evidence and
> wire traces in [QA/](./QA/).

A research agent that turns an anomaly into an evidenced root-cause report:
it retrieves correlated logs and metrics from a vector-store backend, reasons
over them, and writes an RCA where every claim cites a retrieved record.

**Source experiment:** [llm-rca](https://github.com/open-experiments/Telco-AIX/tree/main/llm-rca)
(Classic-AI → GenAI model chaining with FAISS log association), reusing the
5gprod dataset and the per-NF vector stores its `preprocess_data.py` builds.

**Harness:** custom two-phase loop (teaching; same OpenAI-compatible client
101 uses, here split into investigate and write phases). A product harness
can drive the same skills over MCP (see below).

## Walkthrough video

A narrated walkthrough (3:33) — the problem, then the step-by-step agentic
solution over the live RHOAI portal on our reference cluster Rome, on Red Hat OpenShift AI 3.6.
Click the poster to play or download:

[![201 · RCA Investigator — narrated walkthrough](./images/walkthrough-poster.png)](./images/201-rca-investigator.mp4)

## Architecture

![201 RCA Investigator architecture](./images/architecture.png)

The zones carry 201's packaging lesson. The agent pod is an ephemeral Job:
two phases, a thin retrieval client, a trace emitter — and nothing else.
The index it depends on lives in a separate in-cluster Deployment (the RAG
service, pattern 2), so re-indexing, retriever swaps, and scaling never
touch the agent. The same cluster zone provides vLLM (which serves both
the agent and its judge) and MLflow (which receives both traces and
verdicts). External stays external: the source dataset, the MaaS alt
path, and the offline laptop mode.

## Solution flow

1. An anomaly event arrives (the same telemetry tools 101 built; the
   Isolation Forest output is the trigger).
2. The agent plans a retrieval: which NF, which incident window, which
   evidence it still lacks.
3. The retrieval MCP tool queries the RAG service backend, a separately
   deployed FAISS vector-store service (pattern 2); the index never lives
   inside the agent pod. It indexes only the records listed in a manifest
   of hashes written from the reviewed data at build time
   (`CORPUS_MANIFEST`): course [304](../304-agent-secops/) showed planted
   records otherwise pass the citation check.
4. Inference is routed at two levels: an AI gateway keeps short turns on a
   small CPU model, and in MaaS the agent names its model per phase
   (Gemma 4 investigates, Qwen3.6 writes the causal analysis).
5. The agent emits the RCA report to external storage, with citations back
   to the retrieved records, and the session ends clean.
6. After the run, an LLM judge scores the report's evidence-grounding and
   attaches the verdict to the trace — quality is measured, not assumed.

## Observability and evaluation on RHOAI

Live captures from the Rome cluster (Develop & train → Experiments →
`201-rca-investigator`), not mockups.

The agent needs no bespoke telemetry code — `mlflow.openai.autolog()`
plus the workspace shim, and every LLM call becomes a trace with token
and latency accounting:

![GenAI observability overview](./images/rhoai/genai-overview.png)

The trace list shows the two-phase economics directly — many small
investigate calls, one large cited write-up:

![Traces](./images/rhoai/traces-list.png)

And the write-up trace carries its judge verdict as an assessment. The
`evidence-grounding` judge (`eval/judge_evidence_grounding.py`) ran on the
cluster's own Kimi-Linear on 3.5, and runs on Qwen3.6 through MaaS on 3.6. On 3.5 it was verified both ways:
the cited report scores **yes**, a tool-loop trace with no report scores
**no**. RHOAI 3.5 EA2 findings on the dashboard's server-side judge
runner are documented in [deploy/](./deploy/):

![Trace assessments](./images/rhoai/trace-assessments.png)

201 deliberately adds no new data infrastructure: the judge runs as a
one-shot in-cluster Job and everything lands in the same workspace
MLflow that 101 set up — the platform investment amortizes across
courses instead of each one growing its own stack.

## Blueprint mapping

| Blueprint component | Here |
|---------------------|------|
| Harness | `agent/rca_agent.py` two-phase loop in the pod (investigate → write) |
| Skill backend (pattern 2) | FAISS RAG service from llm-rca |
| Inference routing | AI gateway: short turns on CPU, the rest via MaaS; Gemma 4 investigates, Qwen3.6 writes (`deploy/ocp/rome/job-rca-routed.yaml`) |
| Ephemeral sessions | report externalized, no state in the loop |
| Observability | stdout trace + MLflow autolog (tokens, latency, per-call traces) |
| Evaluation | LLM-as-a-Judge `evidence-grounding` on the platform's own served model (`eval/`) |

## What it teaches

1. RAG as a skill backend, not an in-process index.
2. Cost-aware model routing inside one agent task.
3. Evidence discipline: ungrounded sentences are bugs.
4. Evaluation as platform data: judge verdicts live on the traces they
   score, produced by the same vLLM endpoint the agent uses — no external
   grading API.

## Run it

```bash
pip install -r requirements.txt
uvicorn backend.rag_service:app --port 8201 &   # RAG backend (pattern 2)

python3 agent/rca_agent.py --offline             # deterministic, no LLM
cp .env.example .env                             # then live:
python3 agent/rca_agent.py "Produce an RCA for the most severe current incident."
```

The report lands in `reports/` with record-id citations. Knobs:
`RCA_MAX_TURNS` (investigation budget), `RCA_REPORT_MAX_TOKENS` (report
budget), `RCA_DISABLE_THINKING` (Qwen hybrid-reasoning off for the write-up;
see QA/README findings). Requires `../101-noc-assistant/data/` (ships with
the repo) or set `DATA_DIR`.

The retriever is TF-IDF for dependency-light classrooms; the source llm-rca
experiment used OpenAI embeddings + FAISS, and swapping the `Retriever`
class is a backend-only change, which is the pattern-2 lesson.

For MCP-native harnesses (a product harness such as OpenClaw, as in [401](../401-skilled-governed/), or a gateway in front), the same
skills are exposed as a stdio MCP server:

```bash
python3 tools/retrieval_mcp.py
```

To judge the latest traces (needs the `MLFLOW_*` and `HOSTED_VLLM_*` envs
of the rome overlay):

```bash
python3 eval/judge_evidence_grounding.py --latest 3
```

## Deploy on OpenShift

One image, two roles: the RAG backend as Deployment + Service, each RCA as
a Job calling it over Service DNS. The `rome` overlay adds the MLflow
tracking wiring and the judge's vLLM endpoint config. See
[deploy/](./deploy/).

## Status

**Complete, QA-passed, live on Rome.** The two-phase RCA agent and the
FastAPI RAG backend run on the cluster (backend as Deployment +
Service, each investigation as a Job over Service DNS). Every LLM call
is traced in workspace MLflow via autolog, the small-vs-large routing
economics are visible per trace, and the evidence-grounding LLM judge
attaches its verdict to the very trace it scores, using the cluster's
own model. Cited RCA reports from live runs are in
[reports/](./reports/); the `QA/` pack carries deterministic and
wire-logged live evidence. No mockups.
