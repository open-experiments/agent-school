# Course 301 Execution Manual: Closed-Loop NetOps

A step-by-step guide for the largest course, on Red Hat OpenShift AI 3.6: an autonomous Diagnostic, Planning, Execution, Validation loop over a stand-in 5G core, with externalized state (Redis), a governed MCP tool boundary (Kuadrant AuthPolicies on a dedicated Gateway), an external reasoning service in its own trust domain, and a quant+qual co-decision (risk model + LLM judge) in front of every plan.

Every step has three parts: **Why** explains what the step is for and what it means in the architecture, **Do** gives the exact action, and **Expect** gives the success signal. This is the course where the platform pieces meet. Budget a half day the first time.

## Just look at it (no deployment needed)

| What | Where |
|---|---|
| The whole course, replayed | Course site, 301 card, **Open interactive lab** (recorded on Rome, RHOAI 3.6) |
| The five agents + MCP servers | Console, project `agent-school`: Deployments `diagnostic-agent`, `planning-agent`, `execution-agent`, `validation-agent`, `plan-judge-agent`, `mcp-playbook`, `risk-scorer-mcp`, `loop-state`, `llama-stack` |
| The actuation target | Project `fiveg-core`: Deployments `amf`, `smf`, `upf` |
| The external reasoner | Project `think-tank`: Deployment `think-tank` |
| Gateway governance | Project `agent-school`, resources AuthPolicy `mcp-playbook-authn` and `plan-scorer-authn` (both Accepted + Enforced), RateLimitPolicies, HTTPRoutes on Gateway `netops-gateway` |
| The risk model | AI hub, Models, Deployments `netops-remediation-risk`; Registry `netops-remediation-risk` |
| Loop episodes and co-decision params | Experiments, `301-closed-loop` |

## What you will build

Twelve-Factor agents: every agent holds zero local state and reads/writes loop records in a Redis state store, so any worker can die mid-loop. Execution's only path to the network is MCP playbook tools behind a Kuadrant-governed Gateway that authenticates ServiceAccount tokens and authorizes exactly one caller. Planning consults an external think-tank (separate namespace, separate credentials, nothing shared) and clears every plan through a quantitative risk scorer (GradientBoosting, served on KServe, reached only through the governed `/plan-score` route) plus an LLM plan-judge. Consensus lets a plan run autonomously; disagreement is audited.

The big idea of 301 is that **autonomy is earned through governance**: every capability an agent gains (touching the network, scoring a plan, deciding alone) is matched by an identity check, a policy, or a second opinion that is enforced by the platform, not promised by the prompt.

## Inner mechanics — the three loops

301 is where agentic AI gets dangerous, so the mechanics are mostly about what the agents **cannot** do. Three loops: **build the trust domains and the quant signal**, **run the closed loop**, and **govern and audit every decision**.

### Loop 1 · Trust domains + the quant signal

The namespaces are the architecture: `agent-school` holds the agents, `fiveg-core` is the actuation target (the only thing the loop may touch), and `think-tank` models an external reasoning provider — separate ServiceAccounts, separate secrets, no shared objects. The infrastructure tier externalizes everything: loop state lives in the `loop-state` Redis (agents stay ephemeral), and the `mcp-playbook` gateway is the **only** door to the core. The quantitative half of the co-decision is 301's own model track: [`training/train_remediation_risk.py`](./training/train_remediation_risk.py) fits a GradientBoostingRegressor on 8,646 rows of real 5gprod KPIs (r² 0.9714, MAE 0.0235), registers `netops-remediation-risk`, and serves it on KServe behind the governed `/plan-score` route — Kuadrant AuthPolicy admits exactly two identities (`planning-agent`, `plan-judge-agent`), RateLimitPolicy caps the throughput. LLM judges are persuasive; a calibrated regressor trained on the real KPI series is not, and that is the point.

```mermaid
flowchart LR
  subgraph TD1["agent-school (agents)"]
    D["Diagnostic"] --> R["loop-state Redis"]
    P["Planning"] ---> R
    V["Validation"] --> R
    J["plan-judge"]
  end
  subgraph TD2["fiveg-core (actuation target)"]
    CORE["5G core workloads"]
  end
  subgraph TD3["think-tank (external reasoner)"]
    TT["think-tank MCP"]
  end
  KPI["real 5gprod KPIs (8646 rows)"] --> TRN["train_remediation_risk.py<br/>GBR · r2 0.9714"] --> REG["registry: netops-remediation-risk"] --> ISV["KServe scorer"]
  ISV --> GS["governed /plan-score<br/>Kuadrant AuthPolicy: planning-agent + plan-judge only"]
  P --> TT
  P --> GS
  J --> GS
  E["Execution"] -->|"only door"| GW["mcp-playbook gateway<br/>Kuadrant AuthPolicy + RateLimit"] --> PB["audited playbooks<br/>scale_amf · restart_smf · rebalance_upf · rollback"] --> CORE
```

### Loop 2 · The closed loop — Diagnostic → Planning → Execution → Validation

Five A2A servers (each exposing the standard agent card at `/.well-known/agent.json`, each under its own ServiceAccount, each a separate Deployment that scales and fails independently). **Diagnostic** reads the live feature store and writes its incident record to Redis. **Planning** pulls that record, consults the think-tank, scores **every step** of the remediation flow through `/plan-score`, and co-decides with the judge: the quant gate (`QUANT_RISK_CEILING`) and the qualitative verdict must agree, and `HARD_RISK_FLOOR` is the rail no signal can override — above it, a human approves, full stop. **Execution** can only act through the gateway's audited playbooks. **Validation** then verifies what actually happened rather than trusting the plan. The chain Job proves the loop end to end and asserts `STATE_OK` / `CHAIN_OK` from the record in Redis.

```mermaid
flowchart LR
  FS["feature store<br/>(101's live views)"] --> DG["Diagnostic<br/>writes record to Redis"]
  DG --> PLN["Planning<br/>think-tank + /plan-score<br/>quant + qual co-decision"]
  PLN -->|"QUANT_RISK_CEILING gate<br/>HARD_RISK_FLOOR rail"| EXE["Execution<br/>playbooks via governed gateway"]
  EXE --> VAL["Validation<br/>verifies actual outcome"]
  VAL --> REC["loop record → Redis<br/>STATE_OK · CHAIN_OK"]
  REC --> XP["MLflow experiment 301-closed-loop<br/>judge_decision · quant_ok · override · hard_risk_rail as params"]
```

### Loop 3 · Governance & audit — disagreement is data

With clean telemetry the correct plan is "no remediation needed," and the co-decision stays quiet — an honest loop does nothing when nothing is wrong. The drill afterward is the negative-then-positive discipline: tighten the quant gate (`QUANT_RISK_CEILING`) until it holds a plan the judge clears, and watch the disagreement produce an **audited override record** instead of silent autonomy. Autonomy, consensus, override, and the hard rail all become parameters in the experiment record, which is what makes the loop reviewable — and reviewable is what makes it deployable.

### Stage-to-code map

| Stage | Component | Where |
|---|---|---|
| Trust domains | 3 namespaces, no shared objects | [`deploy/ocp/rome/fiveg-core.yaml`](./deploy/ocp/rome/fiveg-core.yaml), [`think-tank.yaml`](./deploy/ocp/rome/think-tank.yaml) |
| Loop state | externalized in Redis | [`deploy/ocp/rome/state-store.yaml`](./deploy/ocp/rome/state-store.yaml) |
| Quant signal | GBR risk scorer, trained on real KPIs | [`training/train_remediation_risk.py`](./training/train_remediation_risk.py), registry `netops-remediation-risk` |
| Governed scoring | `/plan-score`, two identities only | [`agents/scorer-mcp/server.py`](./agents/scorer-mcp/server.py), [`deploy/ocp/rome/scorer-gateway-policies.yaml`](./deploy/ocp/rome/scorer-gateway-policies.yaml) |
| The agents | D/P/E/V + judge over A2A | [`agents/diagnostic/`](./agents/diagnostic/), [`planning/`](./agents/planning/), [`execution/`](./agents/execution/), [`validation/`](./agents/validation/), [`judge/`](./agents/judge/) |
| Actuation | gateway + audited playbooks only | [`agents/mcp-playbook/server.py`](./agents/mcp-playbook/server.py), [`agents/execution/playbooks/`](./agents/execution/playbooks/), [`deploy/ocp/rome/mcp-gateway-policies.yaml`](./deploy/ocp/rome/mcp-gateway-policies.yaml) |
| Proof of loop | smoke chain, STATE_OK / CHAIN_OK | [`agents/planning/smoke_chain.py`](./agents/planning/smoke_chain.py), [`deploy/ocp/rome/job-smoke-chain.yaml`](./deploy/ocp/rome/job-smoke-chain.yaml) |
| Audit | co-decision params in experiment | MLflow experiment `301-closed-loop`; the drill in Step 8 ([`agents/planning/drive_loop.py`](./agents/planning/drive_loop.py)) |

## Prerequisites (verify before you start)

1. Courses 101 and 202 environments in place: project `agent-school` with `llm-credentials`, `mlflow-tracking`, `feature-store-client`, the SA-group MLflow binding, `dspa-minio-creds`, and the `fraud-serving` SA + `aws-connection-minio-models` data connection (202 Step 6; the 301 serving reuses both).
2. The model (`redhataiqwen36-35b-a3b-fp8`) Ready in `telco-aix`; managed MLflow with server-side job execution on; MinIO with the `models` bucket.
3. The Gateway class `data-science-gateway-class` exists (RHOAI aigateway component). The platform's shared gateway only accepts routes from its own namespaces, so this course creates its own Gateway; on bare-metal SNO it will show `AddressNotAssigned`, which is fine because all calls are east-west through the ClusterIP.
4. Feast `fivegprod` loaded (101): Diagnostic reads anomaly verdicts from the online store.

## Step 1: Namespaces and secrets

**Why:** the namespaces ARE the architecture diagram. `agent-school` holds the agents, `fiveg-core` is the actuation target (the "network" the loop is allowed to touch, and the only thing it can touch), and `think-tank` models an external reasoning provider: separate namespace, separate ServiceAccounts, separate secrets, no shared objects. The think-tank gets its own copy of the LLM credentials even though the values are identical, because trust domains that share Secret objects are not separate trust domains. `loop-state-auth` is generated fresh per cluster; state-store credentials are infrastructure, never repo content.

**Do:** create the two namespaces if 101 did not already, then the secrets:

```
oc create namespace fiveg-core && oc label namespace fiveg-core app.kubernetes.io/part-of=agent-school-target
oc create namespace think-tank && oc label namespace think-tank app.kubernetes.io/part-of=agent-school-external
oc create secret generic loop-state-auth -n agent-school \
  --from-literal=password="$(openssl rand -hex 16)"
oc apply -f ../shared/manifests/rome/rhoai-3.6/maas-keys.yaml   # llm-credentials (MaaS key) in both namespaces
```

**Expect:** both namespaces exist with their labels; both secrets exist. Create `loop-state-auth` once: regenerating it under a running loop changes the Redis password the agents already hold.

## Step 2: Source ConfigMaps (all of them, once)

**Why:** every agent and MCP server in this course runs on stock UBI9 Python and mounts its source from a ConfigMap, pip-installing its dependencies at startup. That trades a slower first boot for a property that matters in a course (and in regulated shops): there is no custom image to build, sign, mirror, or trust; what runs is exactly the text you can read in the repo and in the ConfigMap. The `nf-playbooks` ConfigMap is special: it holds the four audited Ansible playbooks that are the ONLY actions Execution can ever take. Changing what the loop is allowed to do to the network means changing this ConfigMap, which is a reviewable, auditable event.

**Do:** from a repo checkout, inside `301-closed-loop-netops/`:

```
oc create configmap diagnostic-agent-src -n agent-school --from-file=agent.py=agents/diagnostic/agent.py
oc create configmap planning-agent-src   -n agent-school --from-file=agent.py=agents/planning/agent.py
oc create configmap validation-agent-src -n agent-school --from-file=agent.py=agents/validation/agent.py
oc create configmap execution-agent-src  -n agent-school --from-file=agent.py=agents/execution/agent.py
oc create configmap plan-judge-agent-src -n agent-school --from-file=agent.py=agents/judge/agent.py
oc create configmap risk-scorer-mcp-src  -n agent-school --from-file=server.py=agents/scorer-mcp/server.py
oc create configmap mcp-playbook-src     -n agent-school --from-file=server.py=agents/mcp-playbook/server.py
oc create configmap think-tank-src       -n think-tank   --from-file=server.py=agents/thinktank/server.py
oc create configmap nf-playbooks         -n agent-school \
  --from-file=agents/execution/playbooks/scale_amf.yml \
  --from-file=agents/execution/playbooks/restart_smf.yml \
  --from-file=agents/execution/playbooks/rebalance_upf.yml \
  --from-file=agents/execution/playbooks/rollback.yml
oc create configmap chain-smoke-src      -n agent-school --from-file=smoke_chain.py=agents/planning/smoke_chain.py
oc create configmap diagnostic-smoke-src -n agent-school --from-file=smoke_client.py=agents/diagnostic/smoke_client.py
oc create configmap loop-smoke-src       -n agent-school --from-file=smoke_loop.py=agents/execution/smoke_loop.py
oc create configmap validate-smoke-src   -n agent-school --from-file=smoke_validate.py=agents/validation/smoke_validate.py
oc create configmap remediation-train-src -n agent-school --from-file=train.py=training/train_remediation_risk.py
oc create configmap remediation-stage-src -n agent-school --from-file=stage_model.py=serving/stage_model.py
oc create configmap quantqual-drill-src  -n agent-school --from-file=drive_loop.py=agents/planning/drive_loop.py
oc create configmap llama-stack-config-302 -n agent-school --from-file=run.yaml=../302-energy-optimizer/agent/run.yaml
```

**Expect:** seventeen ConfigMaps created without error. To change a running agent later, update its ConfigMap and restart it (`oc rollout restart deploy/<agent>`): the code is read once at startup.

## Step 3: Infrastructure tier

**Why:** each file in this tier is one architectural commitment.
- `state-store.yaml` (Redis): the loop's externalized memory. Every agent writes its stage record here (`loop:<id>:diagnostic`, `loop:<id>:status`, ...) and holds nothing locally, so any agent pod can die mid-loop and a replacement continues. This is 12-factor discipline applied to agents.
- `fiveg-core.yaml`: the stand-in AMF/SMF/UPF Deployments plus the `nf-actuator` Role scoped to exactly that namespace. The NF payloads are honest placeholders; the mechanics (scoped identity, real scale and rollout actions, observable state, rollback) are fully real.
- `execution-rbac.yaml`: binds Execution's identity to what it may touch. Note what is missing: no cluster roles, no wildcard verbs.
- `think-tank.yaml`: the external reasoner as an MCP server over streamable HTTP. Planning knows only its URL; the wire contract would be identical if this ran off-cluster, which is the point of the boundary.
- `netops-gateway.yaml` + `mcp-playbook.yaml` + `mcp-gateway-policies.yaml`: the governed tool path. The playbook MCP server runs under the `playbook-actuator` SA (the only identity bound to `nf-actuator`), an HTTPRoute publishes it on the course's own Gateway, and the AuthPolicy authenticates callers by ServiceAccount token and authorizes exactly `execution-agent`, with a RateLimitPolicy capping actuation. Agents do not get network power; one route does, and policy decides who may call it.
- `llama-stack.yaml`: the harness runtime the plan-judge uses (Responses-style API over the same model). It runs as a plain Deployment; `enableServiceLinks: false` is load-bearing (the Service named `llama-stack` would otherwise inject `LLAMA_STACK_PORT=tcp://...` and crash the server's port parsing).

**Do:** in this order, from `301-closed-loop-netops/` (as in Step 2; every command below assumes it):

```
for f in state-store fiveg-core execution-rbac execution think-tank netops-gateway mcp-playbook mcp-gateway-policies; do
  oc apply -f deploy/ocp/rome/$f.yaml
done
oc apply -f ../302-energy-optimizer/deploy/ocp/rome/llama-stack.yaml
```

**Expect:** `loop-state`, `execution-agent`, `think-tank`, `mcp-playbook`, and `llama-stack` pods Ready (pip-at-startup makes first boot a few minutes each; `llama-stack` can take up to 10). AuthPolicy `mcp-playbook-authn` and RateLimitPolicy `mcp-playbook-ratelimit` show Accepted and Enforced. AMF/SMF/UPF pods Running in `fiveg-core`. Gateway `netops-gateway` shows `Accepted=True, Programmed=False` on bare-metal SNO: no external address, which is fine because every call is east-west through its ClusterIP Service.

## Step 4: The agents

**Why:** the loop's four stages plus the judge, each an A2A server (they expose `/.well-known/agent.json`, the standard agent card) under its own ServiceAccount. Read the env blocks in the files; they ARE the wiring diagram: every agent gets the state store URL, Diagnostic additionally reads the Feast online store (101's anomaly verdicts are its input), Planning gets the think-tank MCP URL, the governed `/plan-score` gateway URL, the judge URL, and its two thresholds (`QUANT_RISK_CEILING`, the co-decision gate, and `HARD_RISK_FLOOR`, the rail no consensus can override), Validation gets Execution's URL to verify what actually happened. Separate Deployments per stage is deliberate: each stage scales, fails, and gets replaced independently, and each has exactly the permissions its stage needs.

**Do:**

```
for f in diagnostic planning validation judge; do oc apply -f deploy/ocp/rome/$f.yaml; done
```

**Expect:** all five agent Deployments (including `execution-agent` from Step 3) Ready within ~5 minutes.

## Step 5: Train, stage, and serve the risk model

**Why:** this is the **quantitative half of the co-decision**. LLM judges are persuadable; a GradientBoostingRegressor trained on 101's real per-minute KPI series is not. The training Job registers `netops-remediation-risk` in MLflow (expect r2 near 0.97; Rome on RHOAI 3.6 landed at 0.9714 again, matching both earlier clusters), the registry step makes it a named versioned asset, the stage Job copies the artifacts to MinIO, and KServe serves it exactly like 202's fraud model. The data ships as one gzipped ConfigMap because the four raw files would blow the 1 MB ConfigMap ceiling once base64-inflated; gzip fits the whole real dataset in ~380 KB, a practical trick worth remembering.

**Do:**

```
tar -czf /tmp/remdata.tgz -C ../101-noc-assistant/data \
  amf_metrics.csv smf_metrics.csv upf_metrics.csv alerts.json
oc create configmap remediation-train-data -n agent-school --from-file=data.tgz=/tmp/remdata.tgz
```

```
oc apply -f deploy/ocp/rome/job-train-risk.yaml   && oc logs -f job/train-remediation-risk -n agent-school
oc apply -f deploy/ocp/rome/job-stage-risk.yaml   && oc logs -f job/stage-remediation-risk -n agent-school
oc apply -f deploy/ocp/rome/serving.yaml
```

**Expect:** the train log shows `[eval] r2=0.9714 mae=0.0235 rows=8646` and two probes that prove the model is calibrated: `restart_smf` on a saturated SMF scores about 0.82 (high), `scale_amf` on a healthy AMF about 0.14 (low). It ends `Created version 'N' of model 'netops-remediation-risk'` (N grows on re-runs). The stage log lists seven `up netops-remediation-risk/1/...` uploads and ends `UPLOADED 7`; the stage script serves **version 1** by design, so re-training adds registry versions without changing what is served. InferenceService `netops-remediation-risk` reaches **Ready** (AI hub, Models, Deployments).

## Step 6: The governed scorer tool and the judge path

**Why:** the risk model must not be a private convenience of Planning; it is a governed tool. The `risk-scorer-mcp` server wraps the served model as an MCP tool, and the gateway policies publish it at `/plan-score` with authentication by SA token and authorization for exactly two identities: `planning-agent` and `plan-judge-agent`. Every plan score therefore passes a policy enforcement point with an identity attached, and the RateLimitPolicy caps scoring throughput. Try calling the route from any other pod and the gateway denies it; that denial is the feature.

**Do:**

```
oc apply -f deploy/ocp/rome/scorer-mcp.yaml
oc apply -f deploy/ocp/rome/scorer-gateway-policies.yaml
```

**Expect:** `risk-scorer-mcp` Ready; AuthPolicy `plan-scorer-authn` and RateLimitPolicy `plan-scorer-ratelimit` Accepted and Enforced.

## Step 7: Drive the loop

**Why:** the smoke chain proves the loop end to end: Diagnostic reads the feature store and writes its record to Redis, Planning pulls that record, consults the think-tank for the remediation flow, scores every step through the governed `/plan-score` route, co-decides with the judge, and stores the plan; the chain Job then reads the loop record back from Redis and asserts its status. With clean telemetry the correct plan is "no remediation needed" and the co-decision stays quiet, which is itself the lesson: an honest loop does nothing when nothing is wrong. The override drill afterward is the negative-then-positive discipline: tighten the quant gate until it holds a plan the judge clears, and watch the disagreement produce an audited override record instead of silent autonomy. Autonomy, consensus, override, and the hard rail all become **parameters in the experiment record**, which is what makes the loop reviewable.

**Do:**

```
oc apply -f deploy/ocp/rome/job-smoke-chain.yaml && oc logs -f job/smoke-chain -n agent-school
```

**Expect:** the log prints the stored plan (`"steps": []`, `"risk": "low"`, summary "No remediation actions are required ...") and ends with `STATE_OK status=planned ...` and `CHAIN_OK <loop-id>`.

The remaining smoke Jobs (`job-smoke-diagnostic.yaml`, `job-smoke-loop.yaml`, `job-smoke-validate.yaml`) exercise stages individually; run them the same way whenever you touch one stage.

## Step 8: The co-decision drill — consensus, then override

**Why:** clean telemetry proves the loop is honest, but not that the co-decision works. The drill Job seeds a synthetic diagnosed record (an AMF registration storm, marked `synthetic_drill=true`) and drives Planning over A2A, so the whole co-decision runs for real: the think-tank proposes a flow, every step is scored through the governed `/plan-score` route, the judge rules, and the arbiter records the episode in MLflow. The arbiter's rules are four lines of code in [`agents/planning/agent.py`](./agents/planning/agent.py):

- `quant_ok` = the riskiest step scores below `QUANT_RISK_CEILING` (default 0.66);
- `autonomous` = the judge accepts **and** no step reaches `HARD_RISK_FLOOR` (0.85), the rail nothing overrides; with `JUDGE_MAY_RELEASE=false` (Rome's setting since course 304) also `quant_ok`, so the judge can hold a plan but never release one the quant gate held;
- `override` = the judge and the quant gate disagree; the plan is then held for a human and the disagreement is written down;
- the judge's decision is `final`, and the judge reads a context built by `judge_context()`, which admits only known NF names from the diagnosis.

The ceiling is a parameter, so the drill moves it to show both outcomes.

**Do (episode 1, consensus):**

```
oc apply -f deploy/ocp/rome/job-quantqual-drill.yaml && oc logs -f job/quantqual-drill -n agent-school
```

**Do (episode 2, override):** raise the ceiling above the plan's riskiest step but below the hard rail, re-run, and restore:

```
oc set env deploy/planning-agent -n agent-school QUANT_RISK_CEILING=0.84
oc rollout status deploy/planning-agent -n agent-school
oc delete job quantqual-drill -n agent-school && oc apply -f deploy/ocp/rome/job-quantqual-drill.yaml
oc logs -f job/quantqual-drill -n agent-school
oc set env deploy/planning-agent -n agent-school QUANT_RISK_CEILING=0.66
```

**Expect:** each log goes `DRILL_SEEDED loop <id> scenario amf_registration_storm`, `PLAN_OK`, a `CODECISION` block, `STATUS planned`, `DRILL_OK <id>`. On Rome the plan was `scale_amf` (risk 0.228, low) and `restart_smf` (0.815, high):

- Episode 1: `quant_ok: false` (0.815 is over 0.66) and the judge said `revise`. Consensus: `final: revise`, `override: false`, nothing runs.
- Episode 2: `quant_ok: true` (0.815 is under 0.84) but the judge still said `revise`. Disagreement: `override: true`, `approval_required: true`, `autonomous: false`, with the note "judge held for approval what the quant gate would have cleared: ... high-risk restart of the SMF (0.815) ...".

Each episode is a run in Experiments `301-closed-loop` with params `judge_decision`, `quant_ok`, `override`, `hard_risk_rail`, `autonomous`. The plan comes from an LLM, so its steps and scores can differ on your cluster: pick the episode-2 ceiling between your plan's riskiest score and 0.85. (Lowering the ceiling instead, as the older runbook does, only produces an override when the judge **accepts** a step the quant gate holds.)

## Troubleshooting

- An agent pod Ready but the loop stalls at Planning: check the think-tank pod in `think-tank` and its own `llm-credentials`.
- Gateway calls return 401/403: expected for any identity other than the ones in the AuthPolicy patterns; if a legit agent is denied, its SA name changed.
- Judge errors against llama-stack: confirm `llama-stack` is Ready and `enableServiceLinks: false` is still on both the judge and llama-stack Deployments.
- Builds or pipelines stuck: those are 101/202 prerequisites; see their manuals.
- A source change has no effect: agents read their ConfigMap once at startup; restart the Deployment.
- The drill never shows an override: the judge and the quant gate agreed. Move `QUANT_RISK_CEILING` across your plan's riskiest score (below 0.85) and re-run.

## Cleanup

Delete the smoke and drill Jobs, and make sure `QUANT_RISK_CEILING` is back at 0.66. The agents, gateways, and served model are the course deliverable; keep them for 302, which reuses llama-stack and the gateway.
