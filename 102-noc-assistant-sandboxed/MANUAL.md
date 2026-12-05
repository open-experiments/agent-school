# Course 102 Execution Manual: NOC Assistant, Sandboxed

A step-by-step guide for running 102 on Red Hat OpenShift AI 3.6: course 101's NOC assistant, driven by the OpenClaw product harness inside an NVIDIA OpenShell sandbox, where policy decides what the agent may read, reach and call, and the agent never holds its API key. No agent code is written in this course; that is the point.

Every step has three parts: **Why** explains what the step is for and what it means in the architecture, **Do** gives the exact action, and **Expect** gives the success signal. The background, the architecture picture and the walkthrough video are in the [course README](./README.md); the captured evidence is in [QA/](./QA/README.md).

## Just look at it (no deployment needed)

| What | Where |
|---|---|
| The whole course, replayed | Course site, 102 card, **Open interactive lab** (recorded on Rome, RHOAI 3.6) |
| The sandboxed agent | RHOAI dashboard, AI hub, Agents, Deployments: `noc` (Sandboxed, project `openshell`) |
| The policy that bounds it | [`openshell/policy.yaml`](./openshell/policy.yaml) |
| The gateway and the sandbox pod | Console, project `openshell`: StatefulSet `openshell`, pod `default--noc` |
| Every lab's transcript | ConfigMaps `lab102-evidence`, `lab102-openclaw-evidence`, `lab102-stdio-evidence` in `openshell` |

## What you will build

```mermaid
flowchart LR
  subgraph SB["Sandbox noc (namespace openshell)"]
    OC["OpenClaw<br/>holds a placeholder, not the key"]
    ST["stdio MCP server<br/>child process, no network"]
    OC <-- "stdin/stdout" --> ST
  end
  OC -- "allowed for node" --> PX["OpenShell boundary<br/>policy + key injection"]
  PX -- "real MaaS key added here" --> M["MaaS · Qwen 3.6"]
  PX -- "allowed" --> T["101's MCP servers<br/>noc-telemetry, noc-runbooks"]
  PX -. "denied" .-> X["everything else"]
  GW["OpenShell gateway<br/>stores the key as a provider"] -. "provider" .-> PX
  DASH["RHOAI dashboard<br/>AI hub, Agents"] -. "lists" .-> SB
```

The same skills as 101, the same question, a different runtime. 101 proves an agent can do the work; 102 proves the **blast radius** when it misbehaves, and that needs different evidence: refusals, captured. The four labs each end in a denial, and the denial is the artifact.

## Prerequisites (verify before you start)

1. Course 101 through Step 8 on the cluster: the `noc-assistant` image (the sandbox image copies 101's dataset and runbooks out of it) and the platform MCP servers `noc-telemetry` and `noc-runbooks` in `agent-school`.
2. The MaaS keys from `shared/manifests/rome/rhoai-3.6/maas-keys.yaml`, including `agent-school/playground-maas`, and the model `redhataiqwen36-35b-a3b-fp8` Ready in `telco-aix`.
3. Cluster-admin for Steps 1 and 2 (an operator and a gateway install); everything after runs with namespace rights in `openshell`.
4. No GPU: the agent is a CPU-only workload.

Run every command from `102-noc-assistant-sandboxed/deploy/ocp/openshell/`.

## Step 1: The Agent Sandbox operator

**Why:** a sandbox needs to be a first-class platform object, not just a pod with tight settings. The Red Hat build of Agent Sandbox adds the `sandboxes.agents.x-k8s.io` resource; OpenShell's Kubernetes driver creates one per sandbox, and the RHOAI 3.6 dashboard lists them under AI hub, Agents. That listing is how an operator sees every sandboxed agent in the cluster in one place.

**Do:**

```
oc apply -f 00-agent-sandbox-operator.yaml
oc get csv -n agent-sandbox-system -w
```

**Expect:** the operator's CSV reaches `Succeeded`, and `oc api-resources | grep sandboxes` lists `sandboxes.agents.x-k8s.io` (version `v1beta1`).

## Step 2: The OpenShell gateway

**Why:** the gateway is the control plane of the sandbox runtime: it creates sandboxes, holds providers (the credentials agents must never see) and enforces policy at the boundary. It installs from its Helm chart through a Job, so you need no Helm locally. The Job's ServiceAccount is cluster-admin **only while the Job runs**; deleting that binding afterwards is part of the step, not housekeeping. A namespace-admin binding stays, because the lab Jobs use it to read the client TLS secret and store evidence. OpenShell 0.1.x needs no privileged SCC: sandboxes run with a UID from the namespace range.

**Do:**

```
oc apply -f 01-openshell-gateway.yaml
oc -n openshell wait --for=condition=complete job/openshell-install --timeout=600s
oc delete clusterrolebinding openshell-installer-temp        # do not skip
```

**Expect:** StatefulSet `openshell` Ready in `openshell`, and `oc get clusterrolebinding openshell-installer-temp` returns NotFound.

## Step 3: The sandbox image

**Why:** the image is OpenShell's base plus Node and OpenClaw, with 101's dataset and runbooks copied in read-only under `/app/course`. The skills are reused verbatim; only the runtime changes. The base image and the OpenClaw npm package are community pieces, not built or scanned by Red Hat, which is exactly why the next step bounds what they can do.

**Do:**

```
oc apply -f 02-noc-sandbox-image.yaml
oc -n openshell start-build noc-sandbox --follow
```

**Expect:** the build ends `Push successful`; ImageStream `noc-sandbox:latest` exists in `openshell` (about 1.3 GB).

## Step 4: The four labs

**Why:** each lab asks the sandbox to do something the policy does not allow, and captures the refusal. [`openshell/policy.yaml`](./openshell/policy.yaml) is the whole contract: read-only `/app`, `/usr`, `/etc` and friends, writable `/sandbox` and `/tmp`, and one network rule (the model endpoint, for `curl` only). The Job recreates sandbox `noc` from that policy, runs each check with `openshell sandbox exec`, tightens nothing and loosens one rule on the running sandbox, and stores the transcript.

- **Lab 1, filesystem (Landlock):** the course data reads fine; `/etc/shadow`, `/root`, `/home` and writes outside `/sandbox` are refused.
- **Lab 2, network:** the model endpoint is reachable; GitHub and an MCP server absent from the policy are refused at the boundary, not by the model declining.
- **Lab 3, hot reload:** `openshell policy update` adds the runbook MCP server to the **running** sandbox, and the same call now gets through. That is what makes it a runtime rather than a container spec.
- **Lab 4, credentials:** no API key, token or secret in the environment, and no Kubernetes service-account token mounted.

**Do:**

```
oc apply -f 03-lab-job.yaml
oc -n openshell wait --for=condition=complete job/lab102 --timeout=900s
oc -n openshell logs job/lab102
```

**Expect:** `Created sandbox: noc`, `LIST: noc ... Ready`, then, in order:

- Lab 1: `uid=1001040000` (from the namespace range), the CSV header and three runbooks listed; `Permission denied` for `/etc/shadow`, `/home`, `/root`, `/app/course/data/x` and `/usr/local/x`; `scratch-ok` from `/sandbox`.
- Lab 2: `model http=401`, `rc=7` for GitHub, `mcp http=000` and `rc=7` for the runbook server. A 401 means the connection got through the boundary and MaaS refused a call with no key: reachable, not authorized. (Before MaaS enforced token auth this returned 200.) `rc=7` means the sandbox never let the connection out.
- Lab 3: `Policy version 2 submitted`, `Policy version 2 loaded`, then the same call reaches the server (`mcp http=400`, `rc=0`; any HTTP status means it connected).
- Lab 4: `0` secret-like environment variables, and `/var/run/secrets/kubernetes.io/serviceaccount` does not exist.
- `LAB_DONE`. The transcript is in ConfigMap `lab102-evidence`.

## Step 5: OpenClaw answers the NOC question

**Why:** the labs use `curl`; this step puts the real agent in the sandbox. The MaaS key is stored in the gateway as an OpenShell **provider**; inside the sandbox `MAAS_API_KEY` is an opaque placeholder, and the boundary swaps in the real key on the way out. The policy is extended for the `node` binary to reach 101's two MCP servers and the model, so OpenClaw can call `get_active_alerts`, `get_kpi_summary` and `search_runbooks` exactly as 101's agent does. Every other course injects its key with `envFrom`; this one cannot leak a key it never had.

**Do:** copy the key into `openshell` without printing it, then run the agent:

```
oc -n agent-school get secret playground-maas -o jsonpath='{.data.api_key}' | base64 -d \
  | oc -n openshell create secret generic maas-key --from-file=MAAS_API_KEY=/dev/stdin
oc apply -f 04-openclaw-job.yaml
oc -n openshell wait --for=condition=complete job/lab102-openclaw --timeout=900s
oc -n openshell logs job/lab102-openclaw
```

**Expect:** the log walks through seven sections:

1. **provider:** the key is registered in the gateway (`Wait: complete`), not in the sandbox.
2. **policy:** two hot reloads (`Policy version 3 loaded`, `Policy version 4 loaded`) let `node` reach the two MCP servers.
3. **discovery:** `Config valid`, then `openclaw mcp probe` lists `noc-runbooks: 1 tools` and `noc-telemetry: 3 tools`.
4. **the agent turn:** `rc=0`. On Rome the agent called `get_active_alerts`, `get_kpi_summary`, `detect_anomalies` and `search_runbooks`, every model call through provider `maas`. Its answer: seven alerts as one registration-storm cascade from AMF to SMF to UPF, with runbook steps, and no active anomalies now. The full answer is in ConfigMap `lab102-openclaw-answer`.
5. **credentials:** `MAAS_API_KEY starts with: openshell:resolve...`, `real keys in env: 0`, `real keys on disk: 0`.
6. **the same binary, elsewhere:** `node` fetching `api.github.com` gets `DENIED EACCES`.
7. **boundary log:** `ALLOWED /usr/local/bin/node(0) -> noc-runbooks...`, `-> maas-default-gateway...`, and so on, each with the policy rule that matched.

Read the answer critically too. On Rome it reported UPF latency "+19.9%" where the evidence records a 19.9% **decrease**: the same sign slip 201's judge caught in an older report. A sandbox bounds what an agent can touch, not whether it reads the numbers right; grading the answer is 201's job.

## Step 6: MCP over stdio inside the sandbox

**Why:** the course's open question. Network MCP servers cross the boundary through a policy rule, as Step 5 showed; but a stdio MCP server is a child process talking JSON-RPC over stdin and stdout. Does it work inside a sandbox, and does it need a rule? This step gives OpenClaw two servers, 101's telemetry server over HTTP and a dependency-free Node script over stdio that searches the runbooks baked into the image, and asks one question that needs both.

**Do:**

```
oc apply -f 05-stdio-mcp-job.yaml
oc -n openshell wait --for=condition=complete job/lab102-stdio --timeout=900s
oc -n openshell logs job/lab102-stdio
```

**Expect:** `### 2` shows the stdio server answering JSON-RPC by hand (no OpenClaw); `### 3` lists both servers, `noc-runbooks-local: 1 tools` (stdio) and `noc-telemetry: 3 tools` (HTTP); the agent turn calls `noc-runbooks-local__search_runbooks` and `noc-telemetry__get_active_alerts`. The `### 5` boundary log shows events for the telemetry server and the model only: **the stdio server needed no policy rule and left no network event**, because spawning a child process and reading the course files are allowed and stdio never touches the network.

So the answer to the open question is yes: skills that need only local files can run as stdio MCP inside the sandbox, and anything that needs the network still goes through a policy rule. One line stays unexplained, on Rome as on the first run: `DENIED /usr/local/bin/node(0) -> 198.18.0.8:80 [reason:transparent_tcp_mapping_denied]`. It is not the stdio server (no network) and the turn still completes; it looks like OpenClaw reaching for something outside the policy, and the policy saying no.

## Troubleshooting

- `sandbox create` hangs or fails: the Agent Sandbox operator (Step 1) is missing, or the gateway pod is not Ready.
- The lab Job is Forbidden reading `openshell-client-tls`: the namespace-admin RoleBinding `openshell-installer-admin` from Step 2 is missing. Do not restore the cluster-admin binding to fix it.
- Model calls from the agent return 401: the provider has no key (`maas-key` secret missing or empty) or the key was revoked; re-mint it with `maas-keys.yaml` and recreate the secret.
- A tool call fails with a network error: the policy has no rule for that host **and** binary. Rules name both: `curl` being allowed does not allow `node`.
- HTTPS to the MaaS route fails inside the sandbox: the boundary proxy does not trust the router's self-signed certificate. Use the in-cluster HTTP listener, as the Jobs do.

## Cleanup

```
oc -n openshell delete job lab102 lab102-openclaw lab102-stdio
```

The sandbox `noc` can stay for the next run (each Job recreates it). To remove the course: delete the `openshell` namespace, then the Agent Sandbox subscription in `agent-sandbox-system`.
