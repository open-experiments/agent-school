# 401 QA: two 5G-core skills in an OpenShell sandbox, captured on Rome

Captured on Rome (OpenShift 4.22, RHOAI 3.6) on 2026-12-07 with OpenShell
0.1.2 (102's gateway), OpenClaw 2026.9.8 (102's image) and Qwen3.6-35B-A3B
through MaaS. Same agent, model, tools, sandbox and question in every turn:
*"Why is the 5G core degraded right now? Give the root cause with the evidence
behind it."* Only the skill allowlist changes.

| # | Check | Without skills | With `5gcore-triage` + `5gcore-rca` | Evidence |
|---|---|---|---|---|
| 1 | Skills visible to the model | 0 | 2, and none of OpenClaw's bundled ones | `lab401-skills.log` `### 4-*` |
| 2 | Investigates with the 5G-core tools | run 1: no, searched the sandbox host instead; run 2: yes | yes, both runs: alerts, KPI summary, anomalies, runbooks | `### 4-*` tool calls |
| 3 | Retrieves evidence from the knowledge service | no | yes, 2 queries per run (`curl`, allowed by policy) | `### 7` boundary log |
| 4 | Evidence ids cited in the answer | 0 in both runs | run 1: 7; run 2: 5, each among the knowledge service's top results | `answer-skilled.md` |
| 5 | Conclusion | run 1: "the 5G core is not present on this host"; run 2: SMF session failure | REGISTRATION_STORM on AMF, both runs | `answer-*.md` |
| 6 | Runbook step | none | proposed, not executed (`registration-storm.md`) | `answer-skilled.md` |
| 7 | Case log | none | one line per case in `/sandbox/rca/cases.md` | `### 4-skilled` files |
| 8 | Keys in the sandbox | only the `openshell:resolve...` placeholder; 0 real keys in env or on disk | same | `### 5` |
| 9 | A skill cannot widen its reach | `curl` to the internet refused; `node` to the knowledge service denied (only `curl` may go there) | same | `### 6`, `### 7` |

## Reading the results

- **The skill made the investigation repeatable.** Without a skill the agent
  chose its own approach each time, and the two runs disagreed. With the
  skills both runs followed the same order of work and reached the same
  incident, citing evidence that can be checked.
- **A skill improves like code.** Run 1 ([log](./lab401-run1.log),
  [answer](./answer-run1-skilled.md)) also cited tool results under made-up
  ids (`amf-kpi`, `amf-anomaly`). One added rule in step 5 of `5gcore-rca`
  ("only the ids the knowledge service returned are evidence ids") removed
  them in run 2.
- **The policy is the skill's reach.** Each binary reaches exactly what the
  skill names. The boundary log also shows a few `node` connections refused
  to an address outside the policy (`198.18.0.4:80`, a stand-in OpenShell
  gives unlisted hosts); nothing the skills need.

## Not covered here

- Modules 2 to 4: case memory over 301's episodes, topology retrieval,
  routing, the domain model.

The walkthrough video and the interactive lab replay these logs; see the
[course README](../README.md).
