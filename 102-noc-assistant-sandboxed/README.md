# 102 · NOC Assistant, Sandboxed

> **Status: demonstrated on Rome (RHOAI 3.6, OpenShell 0.1.2, OpenClaw
> 2026.9.8).** OpenClaw answers the NOC question from inside the sandbox,
> calling course 101's MCP tools and the model through MaaS, with an API key
> it never holds. The four labs and the agent run have captured evidence in
> [QA/](./QA/). Install and run:
> [deploy/ocp/openshell/](./deploy/ocp/openshell/) (five files, in order).

```mermaid
flowchart LR
  subgraph SB["Sandbox noc: two pods, two network namespaces"]
    OC["workload pod<br/>OpenClaw, placeholder key<br/>no egress"]
    PX["supervisor pod<br/>policy + key injection"]
    PX -- "dials in :5500" --> OC
  end
  PX -- real MaaS key added here --> M[MaaS gateway] --> Q[Qwen3.6]
  PX -- allowed --> T[MCP: telemetry, runbooks]
  PX -. denied .-> X[Everything else]
  GW[OpenShell gateway<br/>stores the key] -. provider .-> PX
  DASH[RHOAI dashboard<br/>Agents - Deployments] -. lists .-> SB
```

## Walkthrough video

A narrated walkthrough (3:03) — the problem, the sandbox design, and the
captured results, on our reference cluster Rome, on Red Hat OpenShift AI 3.6.
Click the poster to play or download:

[![102 · NOC Assistant, Sandboxed — narrated walkthrough](./images/walkthrough-poster.png)](./images/102-noc-assistant-sandboxed.mp4)

![102 architecture](./images/architecture.png)

The same NOC assistant as [101](../101-noc-assistant/), with the same skills,
answering the same question — inside a sandbox that decides what it may touch.
101 proves an agent can do the work. 102 proves the blast radius when it
misbehaves, and that is a different claim needing different evidence.

**Harness:** [OpenClaw](https://github.com/openclaw/openclaw) (product harness)
running in an [NVIDIA OpenShell](https://github.com/ai-openshell/openshell) sandbox,
created on OpenShift through the Agent Sandbox operator. ([NemoClaw](https://github.com/NVIDIA/NemoClaw)
packages the same pair for a workstation; this course does not need it.) No
agent code is written in this course — that is the point. 101's skills are
reused verbatim, as its two MCP servers.

## What it teaches

1. **The sandbox is the fourth component.** The blueprint's Table 1 names a
   sandbox runtime alongside the harness, the model, and the skills. Courses
   101–302 exercise three of the four; this is the missing one, and it was
   the roadmap's only row marked *Skipped*.
2. **Blast radius is declared, not promised.** [`openshell/policy.yaml`](./openshell/policy.yaml)
   states in YAML what the agent may read, reach, and call. A prompt asking
   an agent to behave is a wish; a Landlock ruleset is a mechanism.
3. **An agent that never holds its own credential.** The MaaS key is stored
   in the OpenShell gateway as a *provider*. Inside the sandbox
   `MAAS_API_KEY` is an opaque placeholder, and the boundary swaps in the
   real key on the way out. Every other course in this repo injects the key
   with `envFrom`. This one does not, and Convention #3 stops being an
   assertion.
4. **The negative result is the deliverable.** Four labs, each ending in a
   refusal that is captured rather than described.
5. **The guard does not share the agent's network.** On Kubernetes,
   OpenShell 0.1.x runs each sandbox as two pods: the agent's pod has no
   egress at all, and a supervisor pod, in its own network namespace, makes
   every allowed connection. A sidecar would have shared the agent's network
   namespace, and NetworkPolicy cannot separate two containers in one pod.
   The [manual](./MANUAL.md#how-the-sandbox-sits-on-kubernetes) shows the
   objects and how the two pods find and trust each other.

## What 102 does not do yet

- **Scale with a HorizontalPodAutoscaler.** A `Sandbox` has no replicas
  field, and an agent is not an interchangeable replica: it has one sandbox
  id, one policy, one workspace. More agents means more sandboxes, each a
  call to the OpenShell gateway, two pods each. Count agents with a
  ResourceQuota, and plan node capacity at two pods per agent (Rome hit the
  250-pod default once; see lesson P-6).
- **Give each agent its own identity.** Both pods of every sandbox run as
  the namespace's one ServiceAccount, `openshell-sandbox`, and the tools see
  one shared MaaS key. OpenShell can mint per-sandbox credentials from a
  SPIFFE identity (provider token grants, issued on OpenShift by the Zero
  Trust Workload Identity Manager), but 102 does not run it. That is the
  proposed course [303](../docs/RoadMap.md#303--constrained--identified-proposed-3xx).
- **Share a supervisor.** OpenShell 0.1.11 adds an experimental shared
  supervisor Deployment; 102 ran 0.1.2, one supervisor per sandbox.

## Relationship to the other courses

| | 101 | 101 OpenClaw track | **102** |
|---|---|---|---|
| Harness | custom loop you read | product harness | product harness |
| Skills | MCP servers | same MCP servers | same MCP servers |
| Runs where | your laptop / a Job | your laptop | **an OpenShell sandbox** |
| Constrains files, network, syscalls | no | no | **yes, declaratively** |
| Holds its own API key | yes | yes | **no** |

Same skills, three ways to drive them — and the third one is the only one
where the platform, not the agent, decides what is reachable.

## The four labs

Each lab ends in a denial, and the denial is the artifact.

1. **Filesystem (Landlock).** The course data and runbooks under
   `/app/course` read fine; `/home`, `/root` and `/etc/shadow` are refused, and
   so is any write outside `/sandbox` and `/tmp`.
2. **Network (policy).** The model endpoint is reachable; GitHub and an MCP
   server absent from the policy are refused at the boundary, not by the
   model declining.
3. **Hot reload.** One rule is added to the policy of the *running* sandbox,
   and the same `curl` now reaches that MCP server: the property that
   distinguishes a runtime from a container spec.
4. **Credential absence.** The sandbox's environment holds no key and no
   Kubernetes service-account token is mounted. With the provider attached,
   `MAAS_API_KEY` is a placeholder, and the model still answers.

## Open question this course answers

**Does MCP-over-stdio survive the sandbox boundary intact?** The OpenShell and NemoClaw
documentation covers managed integrations and policy-gated external APIs
but does not state how stdio MCP servers are treated inside a sandbox. Every
course in this repo depends on that answer: if stdio MCP crosses cleanly, the
whole skill layer transfers unchanged; if it does not, the skills move behind
the gateway as network integrations and the blueprint's "tools go through
MCP" convention acquires a caveat worth teaching.

**Answer (Rome, 2026-12-03): it does.** `05-stdio-mcp-job.yaml` runs a stdio
MCP server inside the sandbox next to an HTTP one; OpenClaw called both,
and the stdio server needed no policy rule and left no network event.
Details in `QA/README.md`, Lab 5.

## Prerequisites

- A container runtime (Docker or Podman) on the host, or the Kubernetes
  driver for the in-cluster path.
- Linux, Apple Silicon macOS, or Windows/WSL2. Sandboxes need Landlock,
  seccomp, and network namespaces; on macOS these come from the container
  VM's kernel.
- An OpenAI-compatible endpoint, registered as an OpenShell *provider* rather
  than exported into the agent's environment.
- No GPU. As with every course here, the agent is a CPU-only workload.

## Why this status line exists

Convention 6 of this repository says claims carry evidence. A course whose
entire subject is *demonstrated* constraint would fail its own premise if it
shipped as documentation of a run nobody made. The run was made on Rome on
2026-12-02 and 2026-12-03; every result is in [QA/](./QA/README.md), and the
roadmap's row 3 moved off *Skipped* on that evidence.
