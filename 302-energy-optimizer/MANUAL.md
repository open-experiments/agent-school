# Course 302 Execution Manual: Energy Optimizer

A step-by-step guide for the sustainability course: a Llama-Stack-harnessed optimizer agent proposes cell-sleep windows, simulates them as Kubernetes Jobs it submits itself, clears every accepted plan through a served energy-efficiency scorer behind a governed gateway route, and gets graded by a GenAI evaluation with an LLM judge.

Every step has three parts: **Why** explains what the step is for and what it means in the architecture, **Do** gives the exact action, and **Expect** gives the success signal.

The course reuses 301's llama-stack, gateway, and serving patterns. Run 301 (or at least its Step 3) first.

## Just look at it (no deployment needed)

| What | Where |
|---|---|
| The whole course, replayed | Course site, 302 card, **Open interactive lab** (recorded on Rome, RHOAI 3.6) |
| The scorer model, served | RHOAI dashboard, AI hub, Models, Deployments, `sustainability-scorer` (project `agent-school`) |
| Registry entry | AI hub, Models, Registry, `sustainability-energy-efficiency` |
| Optimizer episodes (change plans, rounds, sim runs) | Experiments, `302-energy-optimizer` |
| GenAI eval scores | Same experiment, runs `genai-eval-*` (metrics: decision_correctness, groundedness, qos_safety, llm_groundedness) |
| Governance | Project `agent-school`, AuthPolicy `scorer-authn` on HTTPRoute `scorer-route` (path `/score`) |

## What you will build

A LinearRegression scorer (energy efficiency as a function of 11 network KPIs, r2 ~0.88 on the published 100K-row Telco-AIX dataset) trained in-cluster, staged to MinIO, served by MLServer on KServe. An optimizer agent that plans cell-sleep windows, spawns simulation Jobs under a purpose-scoped ServiceAccount (create Jobs, read logs, nothing else), iterates until the plan clears the savings/QoS gates, and records the accepted CHANGE_PLAN. A GenAI eval that replays episodes and scores them, numerically and with the cluster's own LLM as judge.

The big idea of 302 is **simulate before you act, and grade after you decide**: the agent's freedom is bounded by explicit numeric gates, its experiments run as disposable platform workloads, and its judgment is itself judged.

## Inner mechanics — the three loops

302 closes the series with the hardest question: not "did the agent act safely" but "did it **decide well**." Three loops: a **governed scorer**, a **simulate-before-act episode**, and a **GenAI evaluation** that measures the judge itself.

### Loop 1 · The scorer — quantitative truth behind a governed route

A calibrated model scores the energy/QoS trade-off precisely but is blind to context; a reasoning agent sees context but hallucinates numbers. So the quantitative signal gets the same treatment as 301's risk model: [`training/train_sustainability.py`](./training/train_sustainability.py) trains the sustainability regressor, the registry versions it, KServe serves it (`sustainability-scorer`, MLServer, V2), and [`scorer-mcp`](./agent/scorer-mcp/server.py) wraps it as an MCP tool behind the governed `/score` route — Kuadrant AuthPolicy admits exactly two identities (`energy-optimizer`, `judge-agent`). Every efficiency score in every episode passes a policy enforcement point with an identity attached; the agent never talks to the predictor directly.

```mermaid
flowchart LR
  TRN["train_sustainability.py"] --> REG["registry: energy-efficiency v1"] --> ISV["KServe sustainability-scorer<br/>MLServer · V2"]
  ISV --> MCP["scorer-mcp"] --> RT["governed /score<br/>AuthPolicy: energy-optimizer + judge-agent only"]
```

### Loop 2 · The episode — propose, simulate, score, co-decide

The optimizer ([`agent/energy_optimizer.py`](./agent/energy_optimizer.py), driven through OGX / Llama Stack, [`agent/run.yaml`](./agent/run.yaml)) proposes RAN cell-sleep windows — then **simulates before acting**: it submits its own JAX simulation Jobs ([`sim/cell_sleep_sim.py`](./sim/cell_sleep_sim.py)) under the narrowly-scoped `energy-optimizer` ServiceAccount (create/watch Jobs and read pod logs in this one namespace, nothing else — delegation, not abdication), reads their logs, scores the outcome through the governed `/score`, and iterates. The gates are explicit env-config numbers, not prompt language: `MIN_SAVINGS_PCT` (the plan must be worth it), `MAX_QOS_DROP_PCT` (it must not hurt users), `HARD_QOS_FLOOR_PCT` (the rail nothing overrides), `MAX_ROUNDS` (bounded iteration, bounded spend). The judge grounds its qualitative verdict on the **same scorer number**, a code arbiter co-decides, and a `CHANGE_PLAN` is emitted only when the gate clears — the whole episode is one auditable MLflow record in `302-energy-optimizer`.

```mermaid
flowchart LR
  OPT["optimizer proposes<br/>cell-sleep windows (OGX / Llama Stack)"] --> SIM["JAX sim Jobs<br/>sim/cell_sleep_sim.py<br/>scoped SA · Kueue-admitted"]
  SIM --> RES["SIM_RESULT<br/>savings_kwh · qos_dropped_pct · co2"]
  RES --> SC["governed /score"]
  SC --> ARB["code arbiter co-decision<br/>MIN_SAVINGS_PCT · MAX_QOS_DROP_PCT<br/>HARD_QOS_FLOOR_PCT rail · MAX_ROUNDS"]
  JDGE["judge-agent<br/>grounds on the same score"] --> ARB
  ARB -->|"gate clears"| CP["CHANGE_PLAN<br/>episode + accepted_round + windows"]
  ARB -->|"else"| ITR["iterate or stop"]
  CP --> XP["MLflow experiment 302-energy-optimizer<br/>one episode = one auditable record"]
```

### Loop 3 · Measure the judge — agents grading agents

The optimizer's own gates say a plan passed; the eval asks whether the agent **decided well**. [`eval/genai_eval.py`](./eval/genai_eval.py) replays recent episodes and scores them on independent axes: decision correctness (did accept/reject match what the sim numbers justified), numeric groundedness (are claimed figures actually in the sim outputs), QoS safety, and an LLM-judged groundedness pass using the cluster's own model. The scores land as an eval run **next to the episodes they grade** (Rome, RHOAI 3.6: decision correctness 0.875, numeric groundedness 1.0, QoS safety 1.0). The suite caught real defects on its first run — which is the series' closing statement: judges are workloads too, and they get measured. ROI: kWh and CO₂ saved with QoS protected by a rail, not a promise.

### Stage-to-code map

| Stage | Component | Where |
|---|---|---|
| Scorer training | sustainability regressor | [`training/train_sustainability.py`](./training/train_sustainability.py) |
| Scorer serving | KServe + governed /score | [`deploy/ocp/rome/serving.yaml`](./deploy/ocp/rome/serving.yaml), [`agent/scorer-mcp/server.py`](./agent/scorer-mcp/server.py), [`deploy/ocp/rome/scorer-gateway-policies.yaml`](./deploy/ocp/rome/scorer-gateway-policies.yaml) |
| Optimizer | OGX / Llama Stack episode loop | [`agent/energy_optimizer.py`](./agent/energy_optimizer.py), [`agent/run.yaml`](./agent/run.yaml) |
| Simulation | JAX cell-sleep sim, scoped SA, Kueue | [`sim/cell_sleep_sim.py`](./sim/cell_sleep_sim.py), [`deploy/ocp/rome/sim-rbac.yaml`](./deploy/ocp/rome/sim-rbac.yaml), [`job-sim-template.yaml`](./deploy/ocp/rome/job-sim-template.yaml) |
| Co-decision | code arbiter + judge, env-config gates | `MIN_SAVINGS_PCT` · `MAX_QOS_DROP_PCT` · `HARD_QOS_FLOOR_PCT` · `MAX_ROUNDS`, [`agent/judge/agent.py`](./agent/judge/agent.py) |
| Episode audit | one episode = one record | MLflow experiment `302-energy-optimizer` |
| Judge measured | GenAI evaluation suite | [`eval/genai_eval.py`](./eval/genai_eval.py), [`deploy/ocp/rome/job-genai-eval.yaml`](./deploy/ocp/rome/job-genai-eval.yaml) |

## Prerequisites (verify before you start)

1. Project `agent-school` with `llm-credentials`, `mlflow-tracking`, the SA-group MLflow binding, `dspa-minio-creds`, the `fraud-serving` SA and `aws-connection-minio-models` data connection (202 Step 6; the serving stack reuses them).
2. From 301 Step 3: `llama-stack` Deployment Ready (with its `llama-stack-config-302` ConfigMap from `302-energy-optimizer/agent/run.yaml`) and Gateway `netops-gateway` present.
3. The model (`redhataiqwen36-35b-a3b-fp8`) Ready in `telco-aix`; managed MLflow running; MinIO `models` bucket.

## Step 1: Source ConfigMaps and the sim RBAC

**Why:** same pip-at-startup, source-in-ConfigMap pattern as 301: what runs is the text you can read, no custom images. The interesting object is the **sim RBAC**. The optimizer will submit its own simulation Jobs, which means an agent creating workloads on the cluster, and that capability gets the narrowest possible identity: the `energy-optimizer` SA can create and watch Jobs and read pod logs in this one namespace, and nothing else. Compare it mentally with giving an agent a kubeconfig; this is the difference between delegation and abdication.

**Do:** from a repo checkout, inside `302-energy-optimizer/`:

```
oc create configmap sustain-train-src -n agent-school --from-file=train.py=training/train_sustainability.py
oc create configmap sustain-stage-src -n agent-school --from-file=stage_model.py=serving/stage_model.py
oc create configmap sim-src           -n agent-school --from-file=cell_sleep_sim.py=sim/cell_sleep_sim.py
oc create configmap optimizer-src     -n agent-school --from-file=energy_optimizer.py=agent/energy_optimizer.py
oc create configmap genai-eval-src    -n agent-school --from-file=genai_eval.py=eval/genai_eval.py
oc create configmap judge-agent-src   -n agent-school --from-file=agent.py=agent/judge/agent.py
oc create configmap scorer-mcp-src    -n agent-school --from-file=server.py=agent/scorer-mcp/server.py
```

```
oc apply -f deploy/ocp/rome/sim-rbac.yaml
```

**Expect:** seven ConfigMaps plus ServiceAccount `energy-optimizer` with its Role and RoleBinding.

## Step 2: Train and stage the scorer

**Why:** the scorer is the course's ground truth for "did this plan help": energy efficiency as a learned function of 11 network KPIs from the published 100K-row dataset (efficiency defined as 100 minus predicted fault rate, following the source notebook). A deliberately simple model (StandardScaler + LinearRegression, r2 ~0.878) makes a teaching point: the value is not model sophistication, it is that the number the agent optimizes against is versioned, registered, and served instead of hard-coded in the prompt. Train registers it in MLflow; stage bridges it to `s3://models/...` for KServe, the same registry-to-object-store pattern as 202 and 301.

**Do:** the file holds two Jobs; the stage Job waits for nothing, so apply it only after training completes:

```
oc apply -f deploy/ocp/rome/job-train-scorer.yaml      # creates train-sustainability and stage-sustainability
oc logs -f job/train-sustainability -n agent-school
oc logs -f job/stage-sustainability -n agent-school
```

If `stage-sustainability` ran before training finished, delete it and apply the file again.

**Expect:** the train log reports `[eval] mae=3.778 rmse=4.900 r2=0.8784` and ends `Created version 'N' of model 'sustainability-energy-efficiency'` (N grows on re-runs). The stage log lists seven `up sustainability-energy-efficiency/1/...` uploads and ends `UPLOADED 7`: like 202 and 301, the stage script serves **version 1**, so re-training adds registry versions without changing what is served. The model is in AI hub, Models, Registry.

## Step 3: Serve the scorer and govern the route

**Why:** the served scorer becomes a governed tool, exactly like 301's risk scorer: `sustainability-scorer` serves the model over the V2 protocol, `scorer-mcp` wraps it as an MCP tool, and the gateway policies publish it at `/score` with authentication by ServiceAccount token and authorization for exactly `energy-optimizer` and `judge-agent`. The agent never talks to the predictor directly; every efficiency score in every episode passed a policy enforcement point with an identity attached. Governance of tools, not trust in agents, is the series' through-line, and here you build it a second time in twenty minutes, which is the proof it is a pattern.

**Do:**

```
for f in serving scorer-mcp scorer-gateway-policies; do oc apply -f deploy/ocp/rome/$f.yaml; done
```

**Expect:** InferenceService `sustainability-scorer` **Ready** (pip-at-startup, ~2 minutes); `scorer-mcp` Ready; AuthPolicy `scorer-authn` Accepted and Enforced. All the 202 MLServer findings apply (`MLSERVER_PARALLEL_WORKERS=0`, headless predictor Service so call `:8080`).

## Step 4: The judge agent

**Why:** the judge is the qualitative check on the optimizer's plans, and it runs through Llama Stack rather than raw chat completions: the harness gives it a structured Responses-style interface over the same in-cluster model. Architecturally it is one more A2A agent (agent card at `/.well-known/agent.json`, own SA, own Deployment) that consumes the same governed `/score` route as the optimizer, so both the doer and the checker measure with the same governed instrument. `enableServiceLinks: false` matters here for the same port-injection reason as llama-stack itself.

**Do:**

```
oc apply -f deploy/ocp/rome/judge.yaml
```

**Expect:** Deployment `judge-agent` Ready.

## Step 5: Run an optimization episode

**Why:** this is the course's autonomy loop in action, and every part of it is bounded. The agent proposes cell-sleep windows, then **simulates before acting**: it submits `sim-<episode>-r<round>` Jobs under its scoped SA, admitted through the Kueue queue (watch them appear; an agent is creating workloads, using exactly the permission you granted in Step 1), reads their logs, scores the outcome through `/score`, and iterates. The gates are explicit env-config numbers, not prompt language: `MIN_SAVINGS_PCT=3.0` (the plan must be worth it), `MAX_QOS_DROP_PCT=0.5` (the plan must not hurt users), `HARD_QOS_FLOOR_PCT=2.0` (the rail nothing overrides), `MAX_ROUNDS=3` (bounded iteration, bounded spend: the loop allows one extra round of headroom for the judge's revisions, so at most four). The accepted CHANGE_PLAN with its round number and windows is the episode's auditable output, and the whole episode is one MLflow record.

**Do:**

```
oc apply -f deploy/ocp/rome/job-optimize.yaml
oc logs -f job/optimize-episode -n agent-school
oc get jobs -n agent-school -l app=cell-sleep-sim -w     # the agent's own simulation Jobs, admitted through Kueue
```

**Expect:** each round logs `[propose] round N [...]`, `[dispatch] job sim-<episode>-rN submitted through Kueue` and an `[arbiter]` verdict; the episode ends with `CHANGE_PLAN {"episode": ..., "accepted_round": N, "windows": [...]}`. On Rome it took about 3.5 minutes and was accepted in round 1: sleeping cells 0 to 2 from 01:00 to 05:00 cut 93.38 kWh to 88.60 kWh (5.12% saved, 2.39 kg CO2) with 0% QoS dropped; the arbiter recorded `quant_ok: true`, judge `accept`, `override: false`. The episode, each round and each simulation are runs in Experiments `302-energy-optimizer`.

**Then prove the gate closes.** Re-run once with a tightened gate and watch the episode end unaccepted, audited:

```
oc delete job optimize-episode -n agent-school
sed 's/MIN_SAVINGS_PCT, value: "3.0"/MIN_SAVINGS_PCT, value: "15"/' \
  deploy/ocp/rome/job-optimize.yaml | oc apply -f -        # MIN_SAVINGS_PCT=15 for this run only
oc logs -f job/optimize-episode -n agent-school
```

**Expect:** every round is rejected with both signals agreeing (`quant_ok: false`, judge `revise`). On Rome the agent widened the windows to 00:00 to 06:00 and lifted savings to 7.67%, still short of 15%, then proposed the same windows again; after four rounds the log ends `NO_PLAN after 4 rounds (MAX_ROUNDS=3 + 1 for revisions)` and nothing changes on the network. A gate you have only ever seen open is not a gate. The next `oc apply -f deploy/ocp/rome/job-optimize.yaml` runs with the default 3.0 again.

## Step 6: GenAI evaluation

**Why:** the optimizer's own gates say a plan passed; the eval asks the harder question of whether the agent **decided well**. It replays recent episodes and scores them on independent axes: decision correctness (did accept/reject match what the sim numbers justified), numeric groundedness (are the claimed figures actually in the sim outputs), QoS safety, and an LLM-judged groundedness pass using the cluster's own model. The scores land as an eval run in the same experiment, next to the episodes they grade. Agents that grade agents, with the grades stored as platform data, is the series' closing statement, and the numbers below from the reference run give you a baseline to compare against.

**Do:**

```
oc apply -f deploy/ocp/rome/job-genai-eval.yaml
oc logs -f job/genai-eval -n agent-school
```

**Expect:** the log shows `DATASET_OK 302-judge-groundedness 8 records`, `JUDGE_REGISTERED verdict-groundedness`, `TRACE_PROBE OK` and an `EVAL_RUN_ID`, and ends with `EVAL_METRICS {...}` and `GENAI_EVAL_OK native` (MLflow's own `genai.evaluate()` harness ran; `GENAI_EVAL_OK manual` means it fell back to the plain-run path). On Rome: `{"qos_safety/mean": 1.0, "groundedness_numeric/mean": 1.0, "decision_correctness/mean": 0.875}`. EVAL_METRICS lists the three numeric scorers; the LLM judge's yes/no verdict (`verdict-groundedness`) is an assessment on each row's trace, next to the numeric ones (Experiments, `302-energy-optimizer`, Traces tab).

Read those verdicts critically. On Rome the LLM judge said **yes** on 4 of 8 rows while numeric groundedness passed all 8. Its rationales show both kinds of failure worth knowing:

- **A vague instruction makes a vague judge.** The judge agent was first told to accept only if the fault rate was "not elevated", with no number. In this model the fault rate is simply 100 minus efficiency, so the agent invented a meaning each time: about 32% was "low" in one verdict and "critically high" in the next, and the grader rightly flagged those words. The fix was to say what the number is and to judge only against the thresholds given (the grader's pass rate went from 1 in 6 to 4 in 8).
- **The grader still misreads.** The remaining "no" verdicts say a number is missing when it is in `actual_score`, or grade the decision itself, which the instructions tell it not to do.

Same lesson as 201: hand the grader the evidence, and keep the gate in code. Here the gate is `groundedness_numeric`; the LLM verdict is advisory.

## Troubleshooting

- Optimizer cannot create sim Jobs: `sim-rbac.yaml` missing or the Job's `serviceAccountName` changed.
- Judge/optimizer 401 at `/score`: expected for other identities; for these two, check the AuthPolicy pattern matches their SA names exactly.
- llama-stack crash with a port parse error: `enableServiceLinks: false` was dropped from the Deployment.
- Eval judge timeouts: the LLM judge calls the model through MaaS with the `llm-credentials` key; confirm the key is valid and the model is Ready in `telco-aix`.
- An episode prints more rounds than `MAX_ROUNDS`: expected; the loop keeps one extra round for the judge's revisions.

## Cleanup

Delete the episode and eval Jobs (TTL cleans them anyway). The served scorer, judge, and policies are the course deliverable; the whole project can be deleted when the program is done.
