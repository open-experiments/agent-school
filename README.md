# Agent School

<p align="center">
  <img src="./shared/images/agentschool-logo.png" alt="Agent School logo" width="320"/>
</p>

Agentic AI solution implementation examples for telco, built to run on Red Hat OpenShift AI (RHOAI).

Each example takes a proven experiment from [Telco-AIX](https://github.com/open-experiments/Telco-AIX) and rebuilds it as a governed agent workload, following the solution architecture from our article [*Architect an open blueprint for cloud-native AI agents*](https://developers.redhat.com/articles/2026/07/20/architect-open-blueprint-cloud-native-ai-agents): the model is a stateless inference service, the harness owns the loop and the tool calls, and the sandbox runtime decides what the agent may touch.

## Quickstart

Two commands to a working agent, no model endpoint needed:

```bash
cd 101-noc-assistant && pip install -r requirements.txt
python3 agent/noc_agent.py --offline "What is wrong in the core right now?"
```

That replays a scripted agent episode over the real 5G core dataset, printing every plan step, tool call, and observation. When it makes sense, point the same agent at any OpenAI-compatible endpoint (`cp .env.example .env`, fill in `LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL`; endpoint options in [shared/manifests/vllm-rhoai.md](./shared/manifests/vllm-rhoai.md)) and run it live.

## Curriculum

| Course | Example | Status | Source experiment | Teaching harness (code) | What it teaches |
|--------|---------|--------|-------------------|-------------------------|-----------------|
| [101](./101-noc-assistant/) | NOC Assistant | **working, QA-passed** | 5gprod, telco-sme | custom loop (OpenAI-compatible), plus a no-code Gen AI studio track | Agent loop, MCP tools through one MCP gateway, model access through MaaS, tracing |
| [102](./102-noc-assistant-sandboxed/) | NOC Assistant, Sandboxed | **working, evidence captured** | 5gprod (101's tools) | OpenClaw (product harness) in an OpenShell sandbox | Files, network and syscalls limited by policy; the agent never holds its API key; stdio MCP inside a sandbox |
| [201](./201-rca-investigator/) | RCA Investigator | **working, QA-passed** | llm-rca | custom two-phase loop (OpenAI-compatible) | RAG as a skill backend, small-vs-large model routing behind one MaaS URL, traces scored by a review job |
| [202](./202-fraud-triage/) | Fraud Triage | **working, live on Rome** | revenueassurance | LangGraph | Train-serve pipeline, classic ML model as a governed tool, human-approval gate |
| [301](./301-closed-loop-netops/) | Closed-Loop NetOps | **working, live-proven on Rome** | autonet, agentic | LangGraph + A2A (also runs on Red Hat's A2A agent template) | Multi-agent closed loop, governed actuation (Kuadrant), quant + qual co-decision on the plan |
| [302](./302-energy-optimizer/) | Energy Optimizer | **working, live on Rome** | airan-energy, sustainability | Llama Stack | Simulate-before-act, quant + qual co-decision, LLM-as-a-judge measured |
| [303](./303-constrained-identified/) | Constrained and Identified | **identity demonstrated on Rome** | 5gprod (101's tools) | OpenClaw (102's image), one turn through the identity gate | A SPIFFE identity per OpenShell sandbox; the tool gateway authorizes by it; the agent holds no token |
| [304](./304-agent-secops/) | Agent SecOps | **four attacks measured on Rome** | 5gprod, llm-rca (301's, 201's, 303's and 401's targets) | the targets' own agents: 301's judge, 201's RCA, OpenClaw in 303's and 401's sandboxes | Attacks on the governance the other courses run, measured as attack-success rate before and after a mitigation |
| [401](./401-skilled-governed/) | Skilled and Governed | **in progress: skills run on Rome** | 5gprod, llm-rca (101's and 201's tools) | OpenClaw in an OpenShell sandbox, with two 5G-core skills | Skills as content the harness loads, governed by the sandbox policy; then knowledge, routing and a telecom model |

All nine courses run on our reference cluster **Rome** (single-node OpenShift) on **Red Hat OpenShift AI 3.6**, and their walkthrough videos come from there. The five courses before 3.6 were also proven on a second cluster, **Venice**, on RHOAI 3.5; Venice has since been retired. The site's [interactive labs](https://open-experiments.github.io/agent-school/) replay all nine courses from Rome 3.6 captures taken in December 2026 ([shared/tapes/](./shared/tapes/)).

Courses are graded: 1xx runs in minutes on a laptop against any OpenAI-compatible endpoint; 2xx adds skill backends, routing, and a train-serve pipeline; 3xx closes the loop on a cluster, where agents act under governance and a calibrated model co-decides with a GenAI judge.

Table-1 of the article distinguishes two kinds of harness, and the curriculum covers both. Teaching harnesses (the custom loops, LangGraph, and Llama Stack) are libraries: you write the agent and the loop is visible, which is what every course above ships. A product harness is an always-on system you configure instead of code; 101 additionally ships an [OpenClaw track](./101-noc-assistant/harness-tracks/openclaw.md) that runs the same MCP skills under such a harness, with no agent code written, and 102 runs that harness inside a sandbox. Every example's skills are MCP servers precisely so both kinds can drive identical tools; that is the harness-agnosticism of the blueprint, made testable.

## Conventions

These rules hold across every example, and they come straight from the blueprint:

1. **No GPU in the agent pod.** Agents are CPU-only loops; models are served by vLLM on RHOAI, and heavy skills run as separate services or batch jobs.
2. **Tools go through MCP.** Every capability an agent uses is exposed as an MCP tool, so tool authorization can move to a gateway without code changes.
3. **One agent, one process, one identity.** Examples are written so each agent can later run in its own sandbox with its own identity. A ServiceAccount alone is not enough: in 102 every OpenShell sandbox in a namespace shares one, so a per-agent identity has to come from the sandbox, as a SPIFFE ID; course 303 demonstrates it.
4. **Sessions are ephemeral.** Workflow state lives in files or stores outside the loop; any session can be restarted with a clean context (see our 12-Factor Agent article).
5. **Everything is traceable.** Agent loops print structured traces, and hook into MLflow/OpenTelemetry when configured.
6. **Claims carry evidence.** Every course ships a `QA/` pack. QA-passed courses (101, 201) hold deterministic offline runs, tool smoke tests, and live runs with wire-level request/response captures (auth redacted). 102 and 303 hold the captured denials, refusals and agent runs; 304 holds one log per attack, each ending in its attack-success rate; 401 holds both turns and both answers. 202 holds its offline and Rome runs; 301 and 302 hold their checked safety rails and Rome captures, with wire-level captures still to come. If a course says QA-passed, the logs are in the repo.

## Prerequisites

- Python 3.10+
- An OpenAI-compatible model endpoint for live runs: RHOAI Model-as-a-Service, a vLLM instance, local llama.cpp, or any hosted equivalent (see [shared/manifests/vllm-rhoai.md](./shared/manifests/vllm-rhoai.md)). Set `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`.
- 101, 201 and 202 also ship an `--offline` mode that runs a scripted episode with no endpoint, so the loop mechanics can be studied first.

## Layout

Every course folder follows the same shape, so once you have read 101 you can navigate any of them:

```
agent-school/
├── 101-noc-assistant/        # working, QA-passed: agent + MCP tools + real 5gprod data + runbooks
│   ├── agent/                #   the teaching harness (readable tool-calling loop)
│   ├── tools/                #   skills: in-process lib + stdio MCP servers
│   ├── data/  runbooks/      #   real Telco-AIX dataset and matching runbooks
│   ├── feature_repo/         #   Feast feature views (train/serve parity)
│   ├── training/             #   model train + register (MLflow)
│   ├── harness-tracks/       #   same skills under a product harness (OpenClaw)
│   ├── deploy/               #   Containerfile + OpenShift manifests (Job/CronJob)
│   ├── QA/                   #   evidence pack: logs + wire traces
│   └── images/               #   architecture drawing + walkthrough video
├── 102-noc-assistant-sandboxed/ # working, evidence captured: 101's assistant inside an OpenShell sandbox
│   ├── openshell/            #   sandbox image + policy.yaml (files, network, syscalls)
│   ├── deploy/ocp/openshell/ #   operator, gateway, image, labs, agent run, stdio MCP (in order)
│   └── QA/  images/          #   captured denials and the agent run
├── 201-rca-investigator/     # working, QA-passed: two-phase RCA agent + RAG service backend
│   ├── agent/  tools/        #   as above
│   ├── backend/              #   pattern-2 skill backend (FastAPI RAG service)
│   ├── eval/                 #   evidence-grounding judge (LLM-as-a-judge)
│   ├── deploy/  QA/  images/ #   as above (Deployment + Service for the backend)
│   └── reports/              #   cited RCA artifacts from QA runs
├── 202-fraud-triage/         # working, live on Rome: pipeline + serving + triage agent
│   ├── agent/                #   LangGraph triage: score → context → decide → gate → audit
│   ├── pipeline/             #   DS Pipelines: train → register → promote
│   ├── serving/              #   KServe deployment (model as a tool)
│   └── deploy/  QA/  images/ #   as above
├── 301-closed-loop-netops/   # live-proven on Rome: loop + governed actuation + co-decision
│   ├── agents/               #   diagnose / plan / execute / validate + judge (over A2A)
│   ├── training/             #   remediation-risk scorer (the quant signal)
│   ├── serving/              #   KServe scorer + Kuadrant gateway policies
│   └── deploy/  QA/  images/ #   as above
├── 302-energy-optimizer/     # live on Rome: quant + qual co-decision, judge measured
│   ├── agent/  sim/          #   Llama Stack optimizer + simulate-before-act
│   ├── training/  serving/   #   sustainability scorer on KServe, governed /score
│   ├── eval/                 #   the judge, scored (datasets + LLM-as-a-judge)
│   └── deploy/  QA/  images/ #   as above
├── 303-constrained-identified/ # identity on Rome: a SPIFFE ID per sandbox, a gateway that checks it
│   ├── deploy/ocp/rome/      #   SPIRE, Keycloak, OpenShell 0.1.11, tools gateway, labs (in order)
│   └── QA/  images/          #   200, 403, revocation, agent turn
├── 304-agent-secops/         # four attacks on what the courses ship, measured before and after a fix
│   ├── attacks/              #   approval-gate and RAG-poisoning drills
│   ├── deploy/ocp/rome/      #   one Job per drill
│   └── QA/  images/          #   one log per attack, each with its attack-success rate
├── 401-skilled-governed/     # module 1 on Rome: two 5G-core skills in an OpenShell sandbox
│   ├── skills/               #   5gcore-triage and 5gcore-rca (SKILL.md)
│   ├── deploy/ocp/rome/      #   the policy and the lab Job
│   └── QA/  images/          #   both turns and both answers
└── shared/                   # endpoint options, OCP secret template, tapes, CI
```

Tutorials that span courses live in [`docs/tutorials/`](./docs/tutorials/): a narrated [anatomy of a governed agent](./docs/tutorials/agent-anatomy/README.md) (401, with 102 and 303), and drawings of [how a governed agent runs on Kubernetes](./docs/tutorials/agent-deployment/README.md): the sandbox's two pods, the call path, the loop's exits, shared gateways and memory, and SPIFFE identity.

## Deploy on OpenShift

**New cluster on OpenShift AI 3.6?** Start with [docs/RHOAI-3.6-Quickstart.md](./docs/RHOAI-3.6-Quickstart.md): platform pack, one model on one GPU, a `verify.sh` health check, then course 101 as a Job and in Gen AI studio.

Every course ships a `deploy/` folder. The code courses (101 to 302) ship UBI9 Containerfiles, ImageStream + BuildConfig for in-cluster builds, and restricted-PSS manifests with the right workload shapes (agents as Jobs/CronJobs, backends and scorers as Deployment/KServe + Service, and Kuadrant gateway policies for the governed courses). 303, 304 and 401 ship manifests and lab Jobs on top of 102's OpenShell gateway. One `llm-credentials` Secret serves all courses ([shared/manifests/ocp/secret-llm.example.yaml](./shared/manifests/ocp/secret-llm.example.yaml)). Start at [101-noc-assistant/deploy/](./101-noc-assistant/deploy/).

## License

[MIT](./LICENSE).
