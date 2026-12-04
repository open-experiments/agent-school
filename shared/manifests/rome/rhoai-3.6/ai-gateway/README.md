# AI gateway (Praxis AI) on Rome

Agents talk to one address. The gateway decides, per request, whether the
answer comes from the small CPU model or goes on to MaaS and a big GPU model.

```mermaid
flowchart LR
  A[Agent / client] -->|MaaS key + model name| G[AI gateway<br/>Praxis AI]
  G -->|ask| R[route checker]
  G -->|simple request| C[small-cpu<br/>Granite 4.0 H Tiny, CPU]
  G -->|everything else| M[MaaS<br/>keys, plans, limits]
  M --> Q[Qwen 3.6 35B<br/>GPU 1]
  M --> E[Gemma 4 26B<br/>GPU 2]
  G -.->|bad key| X[401]
```

Two levels of control:

| Level | Who | Decides |
|---|---|---|
| 1 | AI gateway | CPU or MaaS, from what the request looks like |
| 2 | MaaS | who may use which big model, and how much (the agent names Qwen or Gemma) |

## What counts as simple

The route checker judges each request on its own. It goes to the CPU model
only when **all** hold (env vars on the `route-checker` Deployment):

| Rule | Default |
|---|---|
| at most `MAX_MESSAGES` messages | 4 |
| prompt text at most `MAX_PROMPT_CHARS` | 2000 (about 500 tokens) |
| at most `MAX_TOOLS` tools offered | 8 |
| a short answer: a tool turn (the answer is a tool call), or `max_tokens` ≤ `MAX_ANSWER_TOKENS` | 512 |

So an agent loop starts on CPU and moves to MaaS as tool results pile up:

```mermaid
sequenceDiagram
  participant A as Agent (asks for Gemma)
  participant G as AI gateway
  participant C as small-cpu
  participant M as MaaS → Gemma
  A->>G: turn 1: 2 messages, 358 chars
  G->>C: simple
  C-->>A: get_incident(...)
  A->>G: turn 2: + tool result, 2630 chars
  G->>M: too long
  M-->>A: retrieve_evidence(...)
```

Mixing models inside one loop has one trap: a small model may send tool
arguments encoded twice, and a bigger model's chat template rejects that
history (HTTP 400). The 101 and 201 agents store arguments as they decoded
them, so the next turn works whichever model takes it.

The caller's key is checked against MaaS first (cached 60 s), so the CPU
path needs the same key as MaaS. A key MaaS rejects gets 401. If MaaS can't
answer the check (it returns the odd 5xx; one retry first), the request goes
to MaaS, which checks the key itself: a hiccup costs a turn its CPU route,
never a valid caller's access.

Every answer carries `x-aigw-route: cpu | maas | deny`. A downgraded answer
also says `"model": "small-cpu"`. Tokens are counted per upstream in the
gateway's `/metrics` (port 9901, `praxis_ai_prompt_tokens_total{cluster="cpu"|"maas"}`),
and the route checker logs every decision with its reason.

## Files

| File | What |
|---|---|
| `build.yaml` | builds Praxis with the experimental `http_callout` filter (not in the published images) |
| `praxis.yaml` | gateway config: listener, callout, branches, upstreams |
| `route_checker.py` | the decision service (Python standard library) |
| `gateway.yaml` | Deployments and Services for both |
| `kustomization.yaml` | puts the two files above into ConfigMaps |
| `small-cpu-netpol.yaml` | lets only the gateway pods reach small-cpu directly |

## Install

```bash
oc new-project ai-gateway
oc apply -f build.yaml && oc start-build praxis-ai -n ai-gateway -F   # ~15 min
oc apply -k . && oc apply -f small-cpu-netpol.yaml
```

`vllm-small-cpu.yaml` (one folder up) gives small-cpu the big models' names
as aliases, so a downgraded request needs no rewriting.

## Try it

```bash
GW=http://praxis.ai-gateway.svc.cluster.local:8080/v1/chat/completions
M=publishers/telco-aix/models/redhataiqwen36-35b-a3b-fp8
# simple: short, no tools, small max_tokens -> x-aigw-route: cpu
curl -si $GW -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d "{\"model\":\"$M\",\"max_tokens\":64,\"messages\":[{\"role\":\"user\",\"content\":\"Say hi\"}]}" | grep -i x-aigw
# no max_tokens -> x-aigw-route: maas
curl -si $GW -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d "{\"model\":\"$M\",\"messages\":[{\"role\":\"user\",\"content\":\"Say hi\"}]}" | grep -i x-aigw
```

## Tested on Rome (2026-12-04)

Single requests (`aigw-route-check` Job):

| Request | Route | Answered by | Time |
|---|---|---|---|
| Qwen named, short, `max_tokens: 40` | cpu | small-cpu | 7.4 s |
| Qwen named, no `max_tokens` | maas | Qwen 3.6 | 0.8 s |
| Gemma named, one tool, short | cpu | small-cpu (tool call) | 6.6 s |
| Gemma named, 3,083-char prompt | maas | Gemma 4 | 0.2 s |
| bad key | deny | 401 from the gateway | 0.1 s |
| small-cpu straight through MaaS | — | 403: MaaS no longer serves it | |

Courses, on images built from commit 163628a: 201
(`201-rca-investigator/QA/rome_aigw_routed_run.log`): turn 1 on CPU, three
tool turns on Gemma, report on Qwen, 23 s. 101
(`101-noc-assistant/QA/rome_aigw_run.log`): turn 1 on CPU, four turns on
Qwen, 21 s.

A CPU turn takes 6 to 9 s against well under a second on a GPU, but costs no
GPU time; that is the trade the thresholds tune.
