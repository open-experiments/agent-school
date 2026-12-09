# Course 202 Execution Manual: Fraud Triage

A step-by-step guide for the 202 Revenue-Assurance course on Red Hat OpenShift AI 3.6: train a fraud model with a Data Science Pipeline, serve it on KServe, and put a LangGraph triage agent in front of it with a real human-approval gate. Every stage is visible in the RHOAI dashboard.

Every step has three parts: **Why** explains what the step is for and what it means in the architecture, **Do** gives the exact action, and **Expect** gives the success signal.

## Just look at it (no deployment needed)

| What | Where |
|---|---|
| The whole course, replayed | Course site, 202 card, **Open interactive lab** (recorded on Rome, RHOAI 3.6) |
| The pipeline and its green run | RHOAI dashboard, Develop & train, Pipelines, project `agent-school`, pipeline `fraud-brf-training` |
| The served model | AI hub, Models, Deployments, `fraud-detector` (project `agent-school`) |
| Registry entry | AI hub, Models, Registry, `revassurance-fraud-brf` |
| Triage runs (parked and escalated) | Develop & train, Experiments, experiment `revassurance-fraud` |
| Object storage | MinIO console, buckets `dspa-agent-school` and `models` |

## What you will build

A KFP v2 pipeline trains a BalancedRandomForest on the published 1M-row billing dataset and registers it in the workspace MLflow. A staging Job copies the model artifacts to MinIO so KServe's storage initializer can pull them. An MLServer runtime serves it speaking the V2 inference protocol. The triage agent scores real cases against the served model; escalations hit a LangGraph interrupt and PARK until a human approval token releases them. You prove the gate in both directions.

The big ideas of 202 are the **full MLOps chain** (pipeline to registry to object store to serving, each stage a named platform artifact) and **human-in-the-loop as an engineered control**, not a promise: the gate is code that provably stops the workflow.

## Inner mechanics — the three loops

202 splits the work the way production fraud systems do: a **pipeline** builds the model, **KServe** serves it, and a **LangGraph agent** decides with a human gate on anything consequential. Classic ML and an agent, each in their lane.

### Loop 1 · Train — the pipeline builds the model

One million real telecom billing records (hf.co/datasets/fenar/revenue_assurance, 1.7% fraud; naive training on that imbalance produces a useless model) flow through a Data Science Pipeline owned by this project's own DSPA stack: [`pipeline/fraud_train_pipeline.py`](./pipeline/fraud_train_pipeline.py) runs `load_data → preprocess → train → evaluate → register` as separate containers with artifacts in the pipeline bucket. `train` fits a BalancedRandomForest, `evaluate` reports fraud-class precision and recall, and `register` turns the result into a named MLflow model version: lineage from dataset to registered model, every step inspectable in the dashboard. The stage Job ([`serving/stage_model.py`](./serving/stage_model.py)) then copies the registered version's artifact tree to MinIO at `s3://models/revassurance-fraud-brf/1/`, making "which bytes is production running" a one-line answer.

```mermaid
flowchart LR
  DS["1M billing records<br/>hf.co/datasets/fenar/revenue_assurance<br/>1.7% fraud"] --> PL["DS Pipeline (DSPA, project-scoped)<br/>load_data → preprocess → train → evaluate → register"]
  PL --> MLF["MLflow model version"]
  MLF --> REG["Model Registry<br/>revassurance-fraud-brf"]
  REG --> STG["stage Job<br/>serving/stage_model.py"]
  STG --> S3["MinIO<br/>s3://models/revassurance-fraud-brf/1/"]
  S3 --> ISVC["KServe InferenceService<br/>fraud-detector (MLServer, V2 protocol)"]
```

### Loop 2 · Serve + decide — the model becomes a tool

KServe pulls the staged artifacts through its storage initializer and serves them behind a stable predictor Service: V2 inference protocol, dashboard visibility, probes, no custom Flask pod to babysit. The [triage agent](./agent/triage_agent.py) is a small LangGraph state machine that consumes that served model as **one tool among several**: score the case over V2, gather account context, decide the route. Clear-cut scores follow a fixed band policy in code; only the uncertain middle band asks the cluster's own LLM (Qwen 3.6 through MaaS), and the LLM can never override the rails. The agent never holds the model weights and the model never guesses about context; that separation is the course.

```mermaid
flowchart LR
  CASE["billing case"] --> SCORE["score<br/>V2 call to fraud-detector"]
  ISVC2["fraud-detector predictor"] --> SCORE
  SCORE --> CTX["gather context"] --> DEC["decide route<br/>band policy, LLM only in the middle band"]
  DEC -->|"clear"| CLR["cleared · audited"]
  DEC -->|"consequential"| GATE["human-approval gate<br/>LangGraph interrupt()"]
  GATE -->|"no APPROVE_TOKEN"| PARK["PARKED as awaiting_approval"]
  GATE -->|"APPROVE_TOKEN + APPROVER identity"| ESC["resumed → escalated"]
  CLR --> AUD["MLflow Experiments<br/>revassurance-fraud · one run per case"]
  PARK --> AUD
  ESC --> AUD
```

### Loop 3 · The gate, proven both directions

The escalate path hits LangGraph's `interrupt()`, a checkpoint that stops the graph cold. Run without an approval token and the consequential cases **park** as `awaiting_approval`; that parked outcome is the evidence the gate is real code, not narrative. Re-run with `APPROVE_TOKEN` (and an `APPROVER` identity), and the same cases resume and complete as `escalated`, with the approver recorded. Both episodes land as runs in the `revassurance-fraud` experiment, so the audit trail shows exactly who approved what. A gate you have only ever seen open is not a gate.

### Stage-to-code map

| Stage | Component | Where |
|---|---|---|
| Training data | published billing dataset | hf.co/datasets/fenar/revenue_assurance |
| Pipeline | 5-step KFP pipeline on the project DSPA | [`pipeline/fraud_train_pipeline.py`](./pipeline/fraud_train_pipeline.py), [`pipeline/import_and_run.py`](./pipeline/import_and_run.py) |
| Registry | named, versioned model | `revassurance-fraud-brf` |
| Staging | registry → object store bridge | [`serving/stage_model.py`](./serving/stage_model.py) |
| Serving | KServe + MLServer, V2 protocol | [`deploy/ocp/rome/serving.yaml`](./deploy/ocp/rome/serving.yaml), InferenceService `fraud-detector` |
| Decision agent | LangGraph state machine, model as a tool | [`agent/triage_agent.py`](./agent/triage_agent.py) |
| Human gate | `interrupt()` + `APPROVE_TOKEN` / `APPROVER` | [`deploy/ocp/rome/job-triage.yaml`](./deploy/ocp/rome/job-triage.yaml) |
| Audit | every case a run | MLflow experiment `revassurance-fraud` |

## Prerequisites (verify before you start)

1. Everything from the [101 manual](../101-noc-assistant/MANUAL.md)'s prerequisites, plus project `agent-school` with `llm-credentials` and `mlflow-tracking` (101 Steps 1 and 2) and the SA-group MLflow binding (`mlflow-workspace-rbac.yaml`, 101 Step 4; the stage Job runs as the `default` SA and relies on it).
2. MinIO running in namespace `minio` with the root secret `minio-root` and bucket `models` (platform pack: `shared/manifests/rome/minio.yaml`).
3. The DSC has `aipipelines` Managed and the DSCI `trustedCABundle` carries the OpenShift service CA (needed for pipeline-to-MLflow TLS).

## Step 1: MinIO credentials for the pipeline stack

**Why:** the pipeline server needs an object store for everything it produces (compiled pipelines, run artifacts, intermediate data), and it authenticates with a project-local Secret. This step copies the MinIO root credentials into the project under the exact key names (`accesskey`/`secretkey`) the DSPA schema expects. Copying data-to-data (never through a file on disk, never committed) is the course's standing rule for secrets: they are runtime wiring, not source code.

**Do:**

```
oc get secret minio-root -n minio -o json | jq '{apiVersion:"v1",kind:"Secret",
  metadata:{name:"dspa-minio-creds",namespace:"agent-school"},type:"Opaque",
  data:{accesskey:.data.MINIO_ROOT_USER,secretkey:.data.MINIO_ROOT_PASSWORD}}' | oc apply -f -
```

**Expect:** Secret `dspa-minio-creds` exists in `agent-school`.

## Step 2: RBAC and the pipeline bucket

**Why:** two authorization facts get established before anything runs. First, the KFP API sits behind kube-rbac-proxy, which authorizes every caller with a SubjectAccessReview on the `datasciencepipelinesapplications/api` resource; the Role and Binding here let the in-cluster import Job (running as the `default` SA) talk to the pipeline server at all. Second, the pipeline's register step logs the trained model to workspace MLflow, and workflow pods run as `pipeline-runner-dspa`, so that SA gets the same namespace-scoped binding the agents use. The bucket Job then creates the DSPA's backing bucket with `boto3` on the public Red Hat Python image.

**Do:**

```
oc apply -f 202-fraud-triage/deploy/ocp/rome/rbac.yaml
oc apply -f 202-fraud-triage/deploy/ocp/rome/job-make-bucket.yaml
oc logs -f job/make-dspa-bucket -n agent-school
```

**Expect:** the log ends with `BUCKET_OK dspa-agent-school created` (`exists` on a re-run).

## Step 3: The pipeline server (DSPA)

**Why:** the DataSciencePipelinesApplication CR asks RHOAI to stand up a complete, project-scoped pipeline stack: API server, scheduler, persistence agent, Argo workflow controller, and a MariaDB, all owned by this workspace. Pipelines being **per-project** matters: your runs, artifacts, and metadata stay inside your governance boundary. Two findings are baked into the spec and worth reading in the file header: the API server trusts the OpenShift service CA (so it can call the managed MLflow over TLS), and the DSP-side MLflow integration is `DISABLED`; lineage is unaffected since the pipeline's own register step logs to MLflow directly.

**Do:**

```
oc apply -f 202-fraud-triage/deploy/ocp/rome/dspa.yaml
oc get dspa dspa -n agent-school -o jsonpath='{range .status.conditions[*]}{.type}={.status}{"\n"}{end}'
```

**Expect:** in 2 to 3 minutes the `ds-pipeline-*` pods are Running and the DSPA shows `Ready=True`. `WebhookReady=False` and `ManagedPipelineValid=False` (reason `NotApplicable`) are cosmetic. The dashboard Pipelines page for the project now works.

## Step 4: Import and run the pipeline

**Why:** the pipeline is compiled, uploaded, and started **in-cluster** by a Job, so a student needs no local KFP tooling and the exact same path works in CI. The training is the point of the course's ML half: a BalancedRandomForest on 1M real billing rows with 1.7% fraud. Each step runs as its own container with its artifacts in the DSPA bucket, and the register step turns the result into a named MLflow model version. When the run goes green you have lineage from dataset to registered model, every step inspectable in the dashboard.

**Do:**

```
oc create configmap fraud-pipeline-src -n agent-school \
  --from-file=fraud_train_pipeline.py=202-fraud-triage/pipeline/fraud_train_pipeline.py \
  --from-file=import_and_run.py=202-fraud-triage/pipeline/import_and_run.py
oc apply -f 202-fraud-triage/deploy/ocp/rome/job-import-pipeline.yaml
oc logs -f job/import-fraud-pipeline -n agent-school
```

**Expect:** the import log prints the pipeline id, version, and `RUN_ID`. Watch the run in the dashboard: Develop & train, Pipelines, Runs. On Rome it went green (11/11 nodes) in about 6 minutes; the `evaluate` step reports fraud precision 0.996 and recall 0.999 on 300,000 held-out rows, and `register` writes a version of `revassurance-fraud-brf` (a new version on every run that trains).

**Re-running?** The pipeline already exists, so the import uploads a new version named by the upload time. KFP also reuses cached step outputs when inputs are unchanged, so a re-run goes green in a minute without training. To train again, set `ENABLE_CACHING=false` in the Job's env: the script then compiles the pipeline with caching off. Each run's register step adds a model version (Rome's replay shows version 3); Step 5 still stages version 1, the first one registered, because [`serving/stage_model.py`](./serving/stage_model.py) pins it.

## Step 5: Stage the registered model to MinIO

**Why:** MLflow's registry stores the model where MLflow lives; KServe's storage initializer pulls models from S3. The stage Job is the bridge: it downloads the registered version's artifact tree from MLflow (`models:/revassurance-fraud-brf/1`) and uploads it to `s3://models/revassurance-fraud-brf/1/`. Making this an explicit, auditable step (rather than serving straight out of the tracking server) is deliberate: the object store is the serving contract, and "which bytes is production running" has a one-line answer.

**Do:**

```
oc create configmap fraud-stage-src -n agent-school \
  --from-file=stage_model.py=202-fraud-triage/serving/stage_model.py
oc apply -f 202-fraud-triage/deploy/ocp/rome/job-stage-model.yaml
oc logs -f job/stage-fraud-model -n agent-school
```

**Expect:** the log lists seven `up revassurance-fraud-brf/1/...` uploads (`MLmodel`, `python_model.pkl`, `requirements.txt` and the rest) and ends with `UPLOADED 7`. The artifacts now sit at `s3://models/revassurance-fraud-brf/1/` (check in the MinIO console). The script stages **version 1** on purpose: later pipeline runs add registry versions, but what is served only changes when you change that pin (and the InferenceService `storageUri`).

## Step 6: Serve it on KServe

**Why:** three objects, one serving story. The **data connection Secret** carries the S3 endpoint and credentials in the annotation format KServe's storage initializer reads; the **ServingRuntime** defines how any MLflow-format model gets served here (stock UBI9 Python that pip-installs MLServer at startup, so there is no custom image to build or mirror); the **InferenceService** binds a specific model URI to that runtime. Serving through KServe (instead of wrapping the model in your own Flask pod) buys the platform behaviours the agent relies on: the V2 inference protocol, dashboard visibility, probes, and a stable predictor Service. Read the file header's findings; `MLSERVER_PARALLEL_WORKERS=0` and the headless-Service port rule will save you an afternoon.

**Do:** create the data connection (the same command is in the header of `serving.yaml`), then apply the serving objects:

```
oc get secret dspa-minio-creds -n agent-school -o json | jq '{apiVersion:"v1",kind:"Secret",type:"Opaque",
  metadata:{name:"aws-connection-minio-models",namespace:"agent-school",
    labels:{"opendatahub.io/dashboard":"true","opendatahub.io/managed":"true"},
    annotations:{"openshift.io/display-name":"minio-models","opendatahub.io/connection-type":"s3",
      "serving.kserve.io/s3-endpoint":"minio.minio.svc.cluster.local:9000",
      "serving.kserve.io/s3-usehttps":"0","serving.kserve.io/s3-region":"minio",
      "serving.kserve.io/s3-useanoncredential":"false"}},
  data:{AWS_ACCESS_KEY_ID:.data.accesskey,AWS_SECRET_ACCESS_KEY:.data.secretkey,
    AWS_S3_ENDPOINT:("http://minio.minio.svc.cluster.local:9000"|@base64),
    AWS_S3_BUCKET:("models"|@base64),AWS_DEFAULT_REGION:("minio"|@base64)}}' | oc apply -f -
oc apply -f 202-fraud-triage/deploy/ocp/rome/serving.yaml
oc get isvc fraud-detector -n agent-school -w
```

**Expect:** ServiceAccount `fraud-serving`, ServingRuntime `fraud-mlserver` and InferenceService `fraud-detector` are created. The predictor pod pip-installs at startup (about 90 s, absorbed by the startupProbe) and the InferenceService goes **Ready**. AI hub, Models, Deployments now lists `fraud-detector`.

## Step 7: Smoke the served model

**Why:** proof, not vibes. The smoke Job sends real rows from the published dataset through the live V2 endpoint and prints the served `fraud_probability`/`fraud_flag` next to the true labels. Passing this step means the whole chain (pipeline, registry, staging, serving) produced a model that answers correctly over the wire, before any agent depends on it. It is also your reference for the V2 request shape when you write your own clients.

**Do:**

```
oc create configmap fraud-infer-smoke-src -n agent-school \
  --from-file=infer_smoke.py=202-fraud-triage/serving/infer_smoke.py
oc apply -f 202-fraud-triage/deploy/ocp/rome/job-infer-smoke.yaml
oc logs -f job/fraud-infer-smoke -n agent-school
```

**Expect:** the log prints `INFER_OK` and a JSON block: the rows' `true_fraud_labels` next to the served `fraud_probability` and `fraud_flag`. On Rome the first five rows are all legitimate, and the served flags agree (probabilities 0.00 to 0.01); the fraud side gets exercised in Step 8.

## Step 8: The triage agent, both directions

**Why:** the finale wires the agent to the served scorer and proves the human gate **in both directions**, mirroring the negative-then-positive discipline the 300-level courses formalize. The agent is a LangGraph state machine: score the case, decide, and for escalations hit an `interrupt` node that stops the graph cold. Run 1 has no approval token, so the escalations PARK as `awaiting_approval`; that parked outcome is the evidence the gate is real code, not narrative. Run 2 supplies `APPROVE_TOKEN` (with an `APPROVER` identity), so the same cases resume and complete as `escalated`, with the approver recorded. Both runs land in Experiments, so the audit trail shows who approved what.

**Do:**

```
oc create configmap triage-agent-src -n agent-school \
  --from-file=triage_agent.py=202-fraud-triage/agent/triage_agent.py
oc apply -f 202-fraud-triage/deploy/ocp/rome/job-triage.yaml          # run 1: no APPROVE_TOKEN
oc logs -f job/fraud-triage -n agent-school
```

Run 2 (approved): delete the Job, uncomment the `APPROVE_TOKEN` env line in `job-triage.yaml`, and apply it again.

**Expect (run 1):** for each of the six cases the log shows `[score]` (the KServe probability), `[context]`, `[decide]` and an `[audit]` record. The four legitimate cases clear; the two fraud cases (probability 1.0) hit `[gate] ... AWAITING_APPROVAL (checkpointed)`. The log ends `TRIAGE_OK {"clear": 4, "awaiting_approval": 2}`.

**Expect (run 2):** the same gate stops the graph, then the token resumes it; the log ends `TRIAGE_OK {"clear": 4, "escalated": 2}`, and each escalated case's audit record carries `"approval": {"required": true, "approved": true, "approver": "revass-oncall@agent-school"}`. Every case is a `triage-case-*` run in the `revassurance-fraud` experiment.

On Rome every case was decided by the code rails (`policy-rail`): the scores were near 0 or 1.0, so none fell in the middle band where the agent asks the LLM. That is the design working: the model and the rails take the clear cases, and the LLM only weighs in when they cannot.

## Troubleshooting

- Import Job 403 against the KFP API: `rbac.yaml` missing (Step 2), or you changed the Job's SA.
- Import Job 409 Conflict on a re-run: a pipeline version with that name exists; leave `VERSION_NAME` unset so the upload time names it.
- Pipeline run green in a minute with no training: KFP reused cached steps; see the re-run note in Step 4.
- Pipeline run never starts (no status, `ds-pipeline-workflow-controller` restarting): the Argo controller cannot read `clusterworkflowtemplates`. Grant it once per cluster, then restart the controller:

  ```
  oc create clusterrole dsp-wc-clusterworkflowtemplates-read \
    --verb=get,list,watch --resource=clusterworkflowtemplates.argoproj.io
  oc create clusterrolebinding dsp-wc-cwt-read-agent-school \
    --clusterrole=dsp-wc-clusterworkflowtemplates-read \
    --serviceaccount=agent-school:ds-pipeline-workflow-controller-dspa
  oc delete pod -n agent-school -l app=ds-pipeline-workflow-controller-dspa
  ```

- Predictor CrashLoop with `no current event loop`: you removed `MLSERVER_PARALLEL_WORKERS=0`.
- Storage initializer auth errors: the data connection Secret's annotations or key names differ from Step 6.
- InferenceService `Ready=True` but `LatestDeploymentReady=False` with reason `AuthProxyPreserved`: informational. KServe kept the existing auth-proxy container to avoid a restart; the model is served.

## Cleanup

Delete the Jobs (TTL cleans them anyway). Delete the InferenceService to free the pod; keep the DSPA if 301 will run next (it reuses `dspa-minio-creds` and the SA patterns).
