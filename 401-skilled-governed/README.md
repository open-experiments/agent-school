# 401 · Skilled and Governed

> **Status: in progress.** Module 1, the skills, runs on Rome (RHOAI 3.6,
> OpenShell 0.1.2, December 7, 2026): with the two 5G-core skills, the same
> OpenClaw agent follows one procedure, retrieves evidence and cites it, and
> reaches the same diagnosis on every run; without them it improvises and the
> runs disagree. The sandbox lets each binary reach only what the skills name.
> Evidence: [QA/](./QA/README.md). Modules 2 to 4 below gather what the
> roadmap still had open for knowledge, routing and the model.

401 is the platform-layer course. The shipped courses each build one agent;
401 adds what those agents share: **skills** (how a role does the job),
**capabilities** (what an agent reaches through MCP), **knowledge** (what
retrieval knows), the **routing** that picks a model per request, and the
**model** itself. Much of that already runs in the shipped courses; the
[map below](#already-in-the-shipped-courses) says where, so 401 builds only
what is missing.

```mermaid
flowchart LR
  subgraph SB["OpenShell sandbox rca401 (102's image and gateway)"]
    OC["OpenClaw agent"] -- reads --> SK["skills/<br/>5gcore-triage<br/>5gcore-rca"]
  end
  OC -- "MCP (node only)" --> T["101's MCP servers<br/>telemetry, runbooks"]
  OC -- "curl only, read-only" --> K["201's knowledge service<br/>4,330 documents"]
  OC -- "model call; key added at the boundary" --> M["MaaS · Qwen3.6"]
  P["sandbox policy"] -. "allows exactly these, by binary" .-> SB
```

## Walkthrough video

A narrated walkthrough (2:15) — the two skills, the policy that bounds them, and the two turns compared, replayed from our reference cluster
Rome, on Red Hat OpenShift AI 3.6. Click the poster to play or download:

[![401 · Skilled and Governed — narrated walkthrough](./images/walkthrough-poster.png)](./images/401-skilled-governed.mp4)

![401 architecture](./images/architecture.png)

A longer, code-level tutorial takes the course apart piece by piece (the loop,
the Kubernetes blueprint, OpenClaw, the skills, OpenShell, SPIFFE identity from
303, the evidence), with pointers on every code panel:
[Anatomy of a governed agent](../docs/tutorials/agent-anatomy/README.md).

The same steps, with every command and its captured output, are in the
[execution manual](./MANUAL.md) and in the course's interactive lab on the
[course site](https://open-experiments.github.io/agent-school/).

## The four modules

| Module | What it builds | Status |
|---|---|---|
| 1 · Skills | Two 5G-core skills, [`5gcore-triage`](./skills/5gcore-triage/SKILL.md) and [`5gcore-rca`](./skills/5gcore-rca/SKILL.md), loaded by OpenClaw inside an OpenShell sandbox; the sandbox policy allows exactly the tools and the knowledge service the skills name | **runs on Rome** |
| 2 · Knowledge | The skill retrieves cited evidence from 201's knowledge service and notes each case in a case log; still to build: case memory over 301's loop episodes, and topology retrieval for blast-radius context | evidence retrieval and case log run; the rest next |
| 3 · Routing | Builds on the AI gateway's CPU-or-MaaS split (rule-based, by request shape): a semantic router that picks the cheapest capable model by meaning, and inference routing across a second model replica; measured as cost and latency per resolved episode on the tapes | next |
| 4 · Domain model | AT&T's OTEL 2.0 in the model slot, measured on the tapes (tool calling, judge groundedness, closed-loop behavior), then tuned with SDG Hub data built from the skills and tapes, folded in with OSFT | next |

## Module 1: what a skill is here

A skill is a `SKILL.md`: a procedure a role owns, written once, versioned in
git, and loaded by the harness. `5gcore-rca` follows the shape of an
explanatory-sequential investigation: measure, detect, correlate, retrieve
evidence, explain with cited ids, advise from the runbook, validate the
citations, publish, note the case. It also says when to stop and hand over.

Three things keep it governed rather than just written down:

1. **The sandbox enforces what the skill names.** The policy allows `node` to
   reach the two MCP servers and `curl` to reach the knowledge service
   read-only. A skill that asked for anything else would be refused at the
   boundary, not trusted.
2. **The agent sees only the skills it is given.** OpenClaw's per-agent
   allowlist (`agents.defaults.skills`) is empty for the baseline turn and
   names the two course skills for the second turn; OpenClaw's own bundled
   skills stay invisible.
3. **The key never enters the sandbox.** As in 102, the MaaS key is a
   provider held by the OpenShell gateway.

## Already in the shipped courses

| Piece | Where it runs today |
|---|---|
| Capabilities as MCP | every course; on 3.6, 101's tools are platform MCPServers in the MCP registry behind one MCP gateway |
| Capability governance | 301 and 302: Kuadrant AuthPolicy and RateLimitPolicy on the tool routes; 303: per-sandbox identity |
| Knowledge (RAG) | 101's Gen AI studio track (Knowledge tab, pgvector) and 201's knowledge service |
| A procedure as versioned content | 101's system prompt `noc-assistant-101`, versioned in the MLflow prompt registry |
| Routing by request | the AI gateway in front of MaaS ([ai-gateway](../shared/manifests/rome/rhoai-3.6/ai-gateway/README.md)) |

## Run it

The [manual](./MANUAL.md) has the steps. In short, with 101, 102 and 201
running on the cluster:

```bash
cd 401-skilled-governed
oc -n openshell create configmap lab401-skills \
  --from-file=5gcore-triage=skills/5gcore-triage/SKILL.md \
  --from-file=5gcore-rca=skills/5gcore-rca/SKILL.md \
  --from-file=policy.yaml=deploy/ocp/rome/policy.yaml \
  --dry-run=client -o yaml | oc apply -f -
oc apply -f deploy/ocp/rome/01-lab-skills-job.yaml
oc -n openshell logs -f job/lab401-skills
```

## Relationship to the other courses

| | 102 | 201 | **401** |
|---|---|---|---|
| Harness | OpenClaw in a sandbox | custom two-phase loop | OpenClaw in a sandbox |
| The procedure lives in | the prompt | the code | a skill file, loaded by the harness |
| Evidence | MCP tools | knowledge service | both, every claim cited by id |
| What enforces the reach | sandbox policy | nothing | sandbox policy, written to match the skill |
