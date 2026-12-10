# How a governed agent runs on Kubernetes

Six drawings, one idea each: how the sandbox's two pods are wired, how a call leaves the sandbox, how one turn of the loop ends, how several agents share the gateways and memory, how a sandbox proves who it is, and who guards what. They complete the video walkthrough in [agent-anatomy](../agent-anatomy/README.md).

Each drawing says which course runs it on Rome. Some are the **target design**: they combine courses and have not run end to end yet, and the drawing says so.

## 1. Creating the sandbox: two pods, one link

```mermaid
flowchart LR
  JOB["Job or CLI<br/>sandbox create, policy"] --> GW["OpenShell gateway<br/>StatefulSet, keeps providers"]
  GW -- creates --> SBX
  subgraph NS["namespace openshell"]
    subgraph SBX["Sandbox: owns both pods and the Service"]
      subgraph AP["Agent pod · network namespace A · NetworkPolicy: no egress"]
        PID1["PID 1: openshell-sandbox<br/>listens on 5500, traps connect()"]
        OC["OpenClaw, its child<br/>the loop · Landlock on files"]
      end
      subgraph SP["Supervisor pod · network namespace B"]
        POL["Policy + L7 proxy<br/>per binary, per host"]
        PRV["Providers<br/>MaaS key, identity token"]
      end
    end
  end
  POL -- "dials in on 5500<br/>TLS + gateway JWT" --> PID1
```

- The **Agent Sandbox operator** adds the `Sandbox` resource; the **OpenShell gateway** creates the Sandbox, and the Sandbox owns both pods. Course 102, [MANUAL](../../../102-noc-assistant-sandboxed/MANUAL.md#how-the-sandbox-sits-on-kubernetes).
- The two pods share no network namespace. Their only link is one TCP connection that the supervisor opens into the agent pod on port 5500 and keeps open for the sandbox's life.
- Kubernetes NetworkPolicy fences the pods: no egress from the agent pod, only the supervisor coming in. OpenShell's own policy decides what each program inside may touch: files through Landlock, network through the supervisor.

## 2. A call leaving the sandbox

```mermaid
sequenceDiagram
  autonumber
  participant OC as OpenClaw (agent pod)
  participant P1 as PID 1 (agent pod)
  participant SV as Supervisor pod
  participant UP as MaaS or MCP server
  OC->>P1: connect(host, port): trapped by seccomp, no real socket
  P1->>SV: open host:port for this binary, over the 5500 link
  SV->>SV: policy check: binary + host allowed?
  alt allowed
    SV->>UP: real connection from the supervisor's pod, key or token added
    UP-->>SV: reply
    SV-->>P1: reply, same link back
    P1-->>OC: reply
  else not in the policy
    SV-->>P1: refused, written to the boundary log
  end
```

- The agent never holds the credential: it sees a placeholder (`openshell:resolve...`), and the supervisor adds the real key on the way out. 401's [boundary log](../../../401-skilled-governed/QA/lab401-skills.log) shows each ALLOWED and DENIED line with its binary and rule.
- It works like a forward proxy that the agent cannot skip, wired in as a reverse tunnel.

## 3. One turn of the loop, and how it ends

```mermaid
flowchart TB
  START["Turn starts: question + skills"] --> MODEL["Model call<br/>chat completions, via the supervisor"]
  MODEL --> ASK{"Tool asked?"}
  ASK -- yes --> TOOL["Run the tool<br/>MCP or HTTP, via the supervisor"]
  TOOL --> LIMIT{"Limit hit?<br/>max turns, Job timeout"}
  LIMIT -- no --> MODEL
  LIMIT -- yes --> STOP["Hard stop"]
  ASK -- no --> ANS["Final answer"]
  ANS --> GATE{"Gate, optional<br/>code or judge"}
  GATE --> DONE["Done, or hand over"]
  DONE -.-> EVAL["Offline evaluation<br/>a judge grades traces"]
```

- The loop runs in the agent pod. **The model decides, the harness does:** the model asks for a skill or a tool, and OpenClaw reads the file or makes the call.
- The normal exit is the model asking for no more tools. The skill's budget (12 tool calls in [5gcore-rca](../../../401-skilled-governed/skills/5gcore-rca/SKILL.md)) is guidance the model follows; the harness's maximum turns and the Job's timeout are the hard caps.
- A gate that must block an action is code in the loop (301's arbiter). An evaluation that measures quality over many runs sits outside it (201's judge, 302's suite).

## 4. Several agents, shared gateways, shared memory (target design)

```mermaid
flowchart LR
  subgraph A["Sandbox A"]
    LA["Agent pod: the loop"] <-->|5500| SA["Supervisor A<br/>policy A, token for A"]
  end
  subgraph B["Sandbox B"]
    LB["Agent pod: the loop"] <-->|5500| SB["Supervisor B<br/>policy B, token for B"]
  end
  SA & SB --> AIGW["AI gateway<br/>quotas, routing, guardrails, metering"]
  SA & SB --> MCPGW["MCP gateway<br/>catalog, checks the token, allows per tool"]
  AIGW --> M1["Qwen3.6 on vLLM"] & M2["Gemma 4 on vLLM"] & M3["Small CPU model"]
  MCPGW --> T1["MCP: telemetry"] & T2["MCP: runbooks"] & T3["MCP: playbooks"]
  MCPGW <--> MEM["Shared memory and context<br/>task state, case memory, scoped by token"]
```

| Guard | Sits on | Sees | Decides |
|---|---|---|---|
| Supervisor | the agent's side, one per sandbox | one agent: its binaries, hosts, credentials | where this agent may go, and with which key or token |
| AI gateway | the models' side, shared | every agent's model traffic | quotas, which model serves a request, guardrails, cost |
| MCP gateway | the tools' side, shared | every agent's tool calls | which tools each identity may call |

- The supervisor guards each agent's way out; the gateways guard the shared services' way in. Neither replaces the other.
- **Memory.** State the harness owns (checkpoints, where a job stands) often goes straight to its store, as 301's agents write stage records to Redis. Memory the model reads and writes is better behind a service, such as a memory MCP server, scoped by identity and audited: course [304](../../../304-agent-secops/README.md) showed that writable memory is attack surface.
- **On Rome today:** 101 and 201 use the AI gateway (Praxis in front of MaaS), and 101 uses the MCP gateway. The sandboxed agents in 401 and 303 call MaaS and the MCP servers directly. The per-tool split by identity is not built yet.

## 5. How a sandbox proves who it is: SPIFFE and SPIRE

| Term | What it means |
|---|---|
| SPIFFE | Secure Production Identity Framework For Everyone: an open standard that gives software, not people, an identity it can prove |
| SPIFFE ID | the workload's name, a URI: `spiffe://rome.narlabs.io/ns/openshell-303/sandbox/default--sbx-a` |
| Trust domain | the root of the names, `rome.narlabs.io`; its public keys (the trust bundle) let anyone check an SVID |
| SVID | SPIFFE Verifiable Identity Document: the signed proof of a SPIFFE ID, as an X.509 certificate or a JWT. 303 uses a JWT-SVID, valid 5 minutes |
| SPIRE | the SPIFFE Runtime Environment: a server that signs SVIDs and an agent on each node that checks which pod is asking. On OpenShift it comes with the Zero Trust Workload Identity Manager |

```mermaid
sequenceDiagram
  autonumber
  participant SR as SPIRE (server + node agent)
  participant SV as Supervisor pod of sbx-a
  participant KC as Keycloak, realm agents
  participant GW as Tools gateway (Kuadrant)
  participant T as noc-telemetry MCP
  Note over SR: ClusterSPIFFEID: supervisor pods in openshell-303, ID = Sandbox name
  SR->>SV: JWT-SVID .../sandbox/default--sbx-a, through the SPIFFE CSI socket
  SV->>KC: client_credentials, SVID as client assertion (jwt-spiffe)
  KC->>KC: signature checked with SPIRE's bundle, subject = client sandbox-a
  KC-->>SV: access token, azp sandbox-a, 5 minutes (cached 60 s)
  SV->>GW: agent's call + Authorization: Bearer
  GW->>GW: AuthPolicy: issuer is realm agents, azp is sandbox-a
  GW->>T: allowed: 200
  Note over GW: sbx-b's token: 403 · no token: 401
  Note over KC: client disabled: the next grant fails, and calls stopped about 50 s later on Rome
```

- The agent's pod has no SPIFFE socket and never holds the SVID or the token. Only the guard can prove who the sandbox is.
- Keycloak keeps no list of SVIDs: it holds one client per sandbox, bound to one SPIFFE ID ([`kc-client.sh`](../../../303-constrained-identified/deploy/ocp/rome/kc-client.sh)), and checks each SVID against SPIRE's public keys.
- All of this runs on Rome in course [303](../../../303-constrained-identified/README.md); the evidence is in its [QA](../../../303-constrained-identified/QA/README.md).

## 6. Who decides what

| Layer | Decides | Where it runs | Example file |
|---|---|---|---|
| Model | the next step | outside, behind MaaS | `openclaw.json`: `models` |
| Harness (OpenClaw) | runs the loop, reads skills, makes calls, counts turns | agent pod | `openclaw.json` |
| Skills | the procedure, the answer's shape, when to stop | files in the agent's workspace | [`SKILL.md`](../../../401-skilled-governed/skills/5gcore-rca/SKILL.md) |
| Sandbox (OpenShell) | what each program may touch, and which credential is added | Landlock in the agent pod; the supervisor pod | [`policy.yaml`](../../../401-skilled-governed/deploy/ocp/rome/policy.yaml) |
| Kubernetes | which pod may talk to which pod | the cluster network | NetworkPolicy, EgressFirewall |
| Identity (SPIFFE) | which sandbox is calling | SPIRE, Keycloak, the tool's gateway | [`06-sandbox-spiffeid.yaml`](../../../303-constrained-identified/deploy/ocp/rome/06-sandbox-spiffeid.yaml) |

**A VM boundary as well.** The two pods are ordinary containers on the node's kernel. For agents that run code they wrote themselves, add a stronger runtime: Kata (OpenShift sandboxed containers, a lightweight VM per pod) or gVisor. OpenShell sets it per sandbox (`runtime_class_name`) or for all of them (Helm `server.defaultRuntimeClassName`), from 0.1.2; 0.1.11 adds `supervisor_runtime_class_name` for the supervisor pod. Not yet tried on Rome.
