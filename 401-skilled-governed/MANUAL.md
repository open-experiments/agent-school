# Course 401 Execution Manual: Skilled and Governed

Module 1: give an OpenClaw agent two 5G-core skills inside an OpenShell sandbox, and compare it with the same agent without them. Background is in the [course README](./README.md); the captured evidence is in [QA/](./QA/README.md).

Every step has **Why**, **Do** and **Expect**. Run commands from `401-skilled-governed/`.

## Just look at it (no deployment needed)

| What | Where |
|---|---|
| The whole course, replayed | Course site, 401 card, **Open interactive lab** (recorded on Rome, RHOAI 3.6) |
| The skills | [`skills/5gcore-triage`](./skills/5gcore-triage/SKILL.md) and [`skills/5gcore-rca`](./skills/5gcore-rca/SKILL.md) |
| The sandboxed agent | RHOAI dashboard, AI hub, Agents: `rca401` (project `openshell`) |
| Both answers, side by side | ConfigMap `lab401-answers` in `openshell`; copies in [QA/](./QA/README.md) |

## What you will build

![The rca401 sandbox: OpenClaw with two skills, its egress allowed by binary](./images/architecture.png)

One OpenClaw agent in one OpenShell sandbox, asked the same 5G-core question twice: once with no skills, once with two. The policy allows `node` to 101's two MCP servers and `curl` to 201's knowledge service, read-only; the MaaS key is added at the boundary. The difference between the two answers is what the skills are worth.

## How a skill reaches the agent

```mermaid
sequenceDiagram
  participant J as Lab Job
  participant G as OpenShell gateway (102)
  participant S as Sandbox rca401
  participant T as MCP servers / knowledge service
  J->>G: create sandbox, attach the MaaS provider
  J->>G: policy: node to the 2 MCP servers, curl to the knowledge service
  J->>S: copy skills into the agent workspace
  J->>S: turn 1, skill allowlist []
  J->>S: turn 2, allowlist [5gcore-triage, 5gcore-rca]
  S->>T: only what the policy allows, by binary
```

## Prerequisites (verify before you start)

1. Course 102 on the cluster: its OpenShell gateway in `openshell`, the `noc-sandbox` image, and the `maas-key` secret (102's Steps 1 to 4).
2. Course 101's MCP servers `noc-telemetry` and `noc-runbooks` in `agent-school`.
3. Course 201's knowledge service `rca-rag` in `agent-school`.

## Step 1: Read the skills

**Why:** a skill is the procedure, written once, read by people and by the agent alike.

**Do:** read [`skills/5gcore-triage/SKILL.md`](./skills/5gcore-triage/SKILL.md) and [`skills/5gcore-rca/SKILL.md`](./skills/5gcore-rca/SKILL.md). Note the tools and the one URL each names: those are what the policy allows in Step 3.

**Expect:** each file has a `name` and a `description` (when to use it) in its header, then the order of work, when to stop, and the output.

## Step 2: Load the skills and the policy

**Why:** the Job reads the skills from these files, so there is one copy.

**Do:**

```bash
oc -n openshell create configmap lab401-skills \
  --from-file=5gcore-triage=skills/5gcore-triage/SKILL.md \
  --from-file=5gcore-rca=skills/5gcore-rca/SKILL.md \
  --from-file=policy.yaml=deploy/ocp/rome/policy.yaml \
  --dry-run=client -o yaml | oc apply -f -
```

**Expect:** `configmap/lab401-skills created` (or `configured`).

## Step 3: Run the two turns

**Why:** the same agent, model, tools and question, with and without the skills, shows what a skill changes.

**Do:**

```bash
oc apply -f deploy/ocp/rome/01-lab-skills-job.yaml
oc -n openshell logs -f job/lab401-skills
```

**Expect** (about 7 minutes):

- `### 2`: three policy versions load: `node` to each MCP server, `curl` to the knowledge service.
- `### 4-plain`: `0 skills visible to the model`. The agent picks its own method: in one captured run it investigated the sandbox host instead of the 5G core, in the other it used the telemetry tools and reached a different conclusion (SMF session failure).
- `### 4-skilled`: `2 skills visible`. Tool calls to alerts, KPI summary, anomalies and runbooks; evidence ids (`alert-0`, `amf-…`) in the answer; a case line written to `/sandbox/rca/cases.md`.
- `### 5`: only the `openshell:resolve...` placeholder; no real key.
- `### 6`: `curl` to the internet is refused, and `node` to the knowledge service is denied: the policy grants each binary only what the skill named.

Save the evidence:

```bash
oc -n openshell get cm lab401-evidence -o jsonpath='{.data.out\.txt}' > QA/lab401-skills.log
```

## Step 4: Change a skill, run again

**Why:** a skill is content. It improves by review, like code.

**Do:** edit a `SKILL.md`, repeat Step 2, then `oc -n openshell delete job lab401-skills` and Step 3.

**Expect:** the skilled turn follows the new text. The QA pack shows one such change: the first run cited tool results under invented ids, and one added sentence fixed it.

## Troubleshooting

- `0 skills visible` in the skilled turn: the skills must sit in the agent's workspace, `$HOME/.openclaw/workspace/skills/<name>/SKILL.md`, not in the current directory.
- More than the two skills visible: OpenClaw's bundled skills show unless the agent allowlist `agents.defaults.skills` names the ones you want; `skills.allowBundled: []` does not hide them.
- A tool call fails with a connection error: the policy rule for that binary and host is missing; see `### 2` and the boundary log in `### 7`.

## Cleanup

```bash
oc -n openshell delete job lab401-skills
oc -n openshell delete configmap lab401-src lab401-skills lab401-evidence lab401-answers
# the sandbox, from any pod with the OpenShell CLI (as in the Job):
#   openshell sandbox delete rca401
```
