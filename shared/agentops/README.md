# Tracing and AgentOps (RHOAI 3.6)

Every agent run becomes **one trace** in MLflow, and a review Job **scores**
those traces and writes the scores back. Nothing to install: MLflow is part
of RHOAI 3.6 (DataScienceCluster component `mlflowoperator`).

```mermaid
flowchart LR
  A[Agent run<br/>101 / 201] -->|spans| M[(MLflow<br/>workspace agent-school)]
  A -->|model calls| G[MaaS gateway]
  R[trace-review Job] -->|read traces| M
  R -->|judge| G
  R -->|scores on each trace| M
  M --> UI[AI hub - Develop & train<br/>Experiments]
```

## 1. One trace per agent run

The agents (`101-noc-assistant/agent/noc_agent.py`,
`201-rca-investigator/agent/rca_agent.py`) add three things to MLflow's
automatic model-call tracing:

| What | Why |
|---|---|
| An `AGENT` root span with the question and the answer | the whole run is one tree, not one trace per model call |
| A `TOOL` span per tool call, with arguments and result | you can see what the agent looked at, and failed tools turn the trace red |
| Tags `course`, `model`, `mode`, and a session (`AGENT_SESSION_ID`) | filter traces, and group runs of one shift or ticket under Sessions |

![One agent run as one trace](images/agent-trace.jpg)

Turn it on with the ConfigMap `mlflow-tracking` (already in the course
overlays). Set `AGENT_SESSION_ID` on the Job to group several runs.

## 2. Review the traces

```bash
oc apply -f trace-review.yaml
oc -n agent-school logs -f job/trace-review     # table, then REVIEW_OK
```

| Score | Kind | Passes when |
|---|---|---|
| `used_tools` | code | the agent called at least one tool |
| `tool_errors` | code | no span in the run failed |
| `latency_budget` | code | the run finished within its budget (101: 60 s, 201: 300 s) |
| `facts_found` | code | every evidence id (`[alert-4]`) and decimal number in the answer appears in a tool result |
| `grounded` | LLM judge (Qwen via MaaS), **advisory** | the answer as a whole sticks to the tool results |

Gate on the code scores. Read `grounded` as a hint: on Rome the Qwen judge
misread long tool results and flipped verdicts between runs (see below).

Each score lands on its trace (open a trace, **Show assessments**) and in the
experiment's **Overview → Quality** tab:

![Quality tab](images/quality-tab.jpg)

## 3. Where to look

AI hub → **Develop & train → Experiments** → project *Agent School* → a course:

| Tab | Shows |
|---|---|
| Overview → Usage | traces, latency, errors, tokens per day |
| Overview → Quality | the review scores over time |
| Overview → Tool calls | which tools the agents call, how often, how slow |
| Traces | every run; open one for the span tree (Details & Timeline) |
| Sessions | runs grouped by `AGENT_SESSION_ID` |
| Evaluation runs | one entry per review |

Cost per team is on the gateway side: MaaS meters tokens per plan and cost
centre (`shared/manifests/rome/rhoai-3.6/README.md`, broker section).

## What the review found on Rome

| Run | Code scores | `grounded` (LLM) | Checked by hand |
|---|---|---|---|
| 101, three runs | all pass | pass on one, FAIL on two | the FAILs are wrong: the judge says the −19.9% belongs to another KPI; the alert feed has `latency_ms: -19.9` |
| 201, run 1 | `facts_found` FAIL: `alert-4`, `alert-5`, `alert-6` | FAIL | right: no tool returned those ids. The small model searched two of three incident types and the writer invented ids for the third |
| 201, run 2 | all pass | pass, later FAIL | the FAIL objects to an interpretation, not a fact |
| 201, after the fix (lessons A-3) | all pass | FAIL | the judge's reason contradicts itself ("claims 2025-01-17 but tools show 2025-01-17 02:42") |

Same traces, same prompt, different verdicts: a 35B model is not a reliable
judge over 10–20k tokens of raw tool JSON. The code check gave the same
answer every time and found the one real defect.

## Not covered here

OpenTelemetry to the cluster's tracing stack (Tempo, console Observe →
Traces) is not installed on Rome. MLflow traces are OpenTelemetry spans, so
they can be exported there later.
