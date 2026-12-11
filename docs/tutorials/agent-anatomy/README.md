# Anatomy of a governed agent

A narrated walkthrough of course [401](../../../401-skilled-governed/README.md), with the sandbox runtime from [102](../../../102-noc-assistant-sandboxed/README.md) and the agent identity from [303](../../../303-constrained-identified/README.md). It goes one part at a time: the loop, how the pieces sit on Kubernetes, the harness (OpenClaw), the skills (`SKILL.md`), the OpenShell sandbox, SPIFFE/SPIRE identity, and the evidence captured on Rome. Every diagram names the files behind each box; every code panel names its file, its duty and where it runs, with numbered pointers that light up as the narration reaches them.

The drawings behind it, one idea each, are in [How a governed agent runs on Kubernetes](../agent-deployment/README.md).

[![Anatomy of a governed agent: narrated walkthrough](./poster.png)](./agent-anatomy-401.mp4)

Watch it on [YouTube](https://www.youtube.com/watch?v=cgOF7wRfAYs), or download the [MP4](./agent-anatomy-401.mp4) (24 minutes).

| Part | What the video shows | The files |
|---|---|---|
| Background | seven parts of a governed agent; the loop every harness runs; model, harness and sandbox as three layers; the model's API versus MCP | (diagrams) |
| Blueprint | who wraps whom: platform operators, the Job, the Sandbox and its two pods, the services outside (MaaS, MCP servers, knowledge, AI and MCP gateways, Kuadrant) | (diagram) |
| Life of an agent | create, deploy, run, scale, govern: who does each, and with which objects | (diagram) |
| Create | the Agent Sandbox operator and the OpenShell gateway, installed once | 102 [`00-agent-sandbox-operator.yaml`](../../../102-noc-assistant-sandboxed/deploy/ocp/openshell/00-agent-sandbox-operator.yaml), [`01-openshell-gateway.yaml`](../../../102-noc-assistant-sandboxed/deploy/ocp/openshell/01-openshell-gateway.yaml) |
| Harness | model by name, skill allowlist, MaaS with a placeholder key, MCP tools, denied tools | `openclaw.json` in 401 [`01-lab-skills-job.yaml`](../../../401-skilled-governed/deploy/ocp/rome/01-lab-skills-job.yaml) |
| Skills | how a skill is chosen; name and description, role and budget, order of work, output, when to stop; citation rules | [`5gcore-triage`](../../../401-skilled-governed/skills/5gcore-triage/SKILL.md), [`5gcore-rca`](../../../401-skilled-governed/skills/5gcore-rca/SKILL.md) |
| Sandbox | two pods and one link; a call leaving the sandbox; two kinds of policy; why OpenShell and not Kubernetes alone; containers versus gVisor and Kata; the key as a provider, files by Landlock, network per binary; one turn end to end; the Job | `maas-profile.yaml`, `run.sh` in the same Job, [`policy.yaml`](../../../401-skilled-governed/deploy/ocp/rome/policy.yaml) |
| Identity | the flow; reading a SPIFFE ID (trust domain versus tenant); one SPIFFE ID per sandbox; Keycloak trusts SPIRE; the token grant; the AuthPolicy | 303 [`06-sandbox-spiffeid.yaml`](../../../303-constrained-identified/deploy/ocp/rome/06-sandbox-spiffeid.yaml), [`04-keycloak-realm.yaml`](../../../303-constrained-identified/deploy/ocp/rome/04-keycloak-realm.yaml), [`kc-client.sh`](../../../303-constrained-identified/deploy/ocp/rome/kc-client.sh), [`09-lab-identity-job.yaml`](../../../303-constrained-identified/deploy/ocp/rome/09-lab-identity-job.yaml), [`08-tools-gateway.yaml`](../../../303-constrained-identified/deploy/ocp/rome/08-tools-gateway.yaml) |
| Many agents | shared AI and MCP gateways (target design); who guards what; shared memory and context | (diagrams) |
| Evidence | 401/200/403 and revocation; with and without skills; the boundary log | 303 [`QA/`](../../../303-constrained-identified/QA/README.md), 401 [`QA/lab401-skills.log`](../../../401-skilled-governed/QA/lab401-skills.log) |

## Rebuild

The frames are generated, not committed. From the repo root:

```bash
python3 docs/tutorials/agent-anatomy/make_frames.py      # pygments + playwright: diagrams and code panels into frames/
python video/produce.py video/specs/anatomy-401.json     # narration and video, as for the course walkthroughs (video/README.md)
```

`panels.json` holds each code excerpt, its duty, where it runs, and its pointers; a pointer names its first and last line by a piece of their text, so the panels stay correct when an excerpt is refreshed from its file. The diagrams are defined in `make_frames.py` and `k8s_diagrams.py`. Scenes with `"layout": "wide"` in the spec give the picture the full width, with the caption in a strip below.
