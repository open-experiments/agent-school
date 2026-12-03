# Template track: start from a Red Hat agent template

301 builds its agents by hand so you can read every line. RHOAI 3.6 also
ships **agent templates**: ready-made starting points you copy and change.
This track runs one of them, unmodified, on the same gateway and model as
the rest of the course, and shows where 301 went further.

**Where to find them.** Dashboard → AI hub → Agents → Catalog (Dev Preview in
3.6). Each card is a folder in
[red-hat-data-services/agentic-starter-kits](https://github.com/red-hat-data-services/agentic-starter-kits).
The catalog is for browsing and reading; you deploy from the repository.

## The template used here: A2A LangGraph ↔ CrewAI

Two agents built with two different frameworks, talking over the A2A
protocol. It is the template closest to 301.

```mermaid
flowchart LR
  U[Client<br/>job-ask.yaml] -- A2A SendMessage --> O[Orchestrator<br/>LangGraph]
  O -- A2A --> S[Specialist<br/>CrewAI + one tool]
  O & S -- API key --> G[MaaS gateway] --> Q[Qwen3.6]
```

## Run it

```bash
oc apply -f a2a-template.yaml
oc -n agent-school start-build a2a-langgraph-crewai --follow      # about 5 minutes
oc -n agent-school rollout status deploy/a2a-crew-agent deploy/a2a-langgraph-agent
oc create -f job-ask.yaml
```

The Job prints both Agent Cards and ends with `A2A_HOP_OK`: the answer
contains a string only the specialist's tool knows, so the request really
went client → LangGraph → CrewAI → tool and back.

Needs: the platform pack and `maas-keys.yaml` from
`shared/manifests/rome/rhoai-3.6/` (the agents read the key from Secret
`llm-credentials`).

Two things the template's README does not tell you (found on Rome):

- Its `curl` example uses the A2A 0.3 method `message/send`. The template is
  built on a2a-sdk 1.x and answers "Method not found"; use `SendMessage`
  with `role: ROLE_USER` and `parts: [{"text": ...}]`, as `job-ask.yaml` does.
- With Qwen, the README's sample question ("Use the web search tool...") is
  answered by the orchestrator alone. Name the specialist in the question
  and it delegates every time (3 of 3).

## What we changed, and what we did not

| | Template's `make deploy` | Here |
|---|---|---|
| Agent code and image | from the repository | the same, built in-cluster from a pinned commit |
| Model endpoint | `BASE_URL`, `MODEL_ID` you type | the MaaS gateway URL, model picked by name |
| API key | a new Secret from your `.env` | the existing `llm-credentials` (a MaaS key) |
| Access | two public Routes | none: in-cluster only (the chat page has no login) |

To open the template's chat page:
`oc -n agent-school port-forward svc/a2a-langgraph-agent 8080` and browse to
`http://localhost:8080`.

## Template versus course 301

| Topic | Template | 301 |
|---|---|---|
| Agents | 2 (orchestrator, specialist) | 5 (diagnostic, planning, execution, validation, judge) |
| Tools | one dummy search tool | governed scorer and playbooks behind a gateway with policies |
| State | none | external loop state store |
| Safety | prompt-injection clause | approval gate, quant + qual co-decision, rollback |
| Trust boundary | none | think-tank in another namespace with its own key and plan |

Use the template to get two agents talking in ten minutes. Use 301 to see
what it takes before such a loop may touch a network.
