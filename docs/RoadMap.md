# Agent School — Roadmap & Stack Alignment

This document maps Agent School against Table 1 of our article [*Architect an open blueprint for cloud-native AI agents*](https://developers.redhat.com/articles/2026/07/20/architect-open-blueprint-cloud-native-ai-agents) — the canonical taxonomy of solution components, roles, and implementation options — and lays out where the curriculum goes next. It is the honest ledger: what the courses already exercise, what they only gesture at, and what is not yet touched. No row is claimed as covered unless code in the repo exercises it.

The working-group deck presents this plan (kickoff November 2026, updated December 2026): [PDF](roadmap/agent-school-roadmap-wg-kickoff-2026-11.pdf) · [PPTX](roadmap/agent-school-roadmap-wg-kickoff-2026-11.pptx) · [sources and build](roadmap/) · [on the site](https://open-experiments.github.io/agent-school/#roadmap).

## Coverage against the article's Table 1

| # | Component (role) | Status | Where in the repo |
|---|------------------|--------|-------------------|
| 1 | Agent blueprint / GitOps *(declare, deploy, version)* | Partial | Kustomize base + `rome/` overlay in 101 and 201; 102 and 202 to 401 ship plain per-cluster manifests; no Helm/ArgoCD GitOps versioning as a lesson |
| 2 | Agent orchestration *(multi-agent coordination, discovery)* | Covered | 301 runs five agents over A2A with AgentCards; AGNTCY Agent-Exchange not touched |
| 3 | Sandbox runtime / supervisor *(constrain files, network, syscalls)* | Covered (December 2026) | 102 runs OpenClaw in an NVIDIA OpenShell sandbox on Rome; files, network and credentials each have a captured denial in [102's QA pack](../102-noc-assistant-sandboxed/QA/README.md) |
| 4 | Harness *(loop, memory, context, tool use)* | Covered | custom loop (101), two-phase loop (201), LangGraph (202, 301), Llama Stack (302), the OpenClaw product harness (101 track, 102, 303, and 401 with skills), and Red Hat's A2A agent template (301 template track) |
| 5 | Agentic loop runtime / Agent-as-a-Service *(server-side loop, trace store)* | Partial | 302 uses OGX (Llama Stack); "server-side loop" is never the explicit lesson |
| 6 | Model *(reasoning service)* | Covered | vLLM on RHOAI serving Qwen3.6 and Gemma 4 (one GPU each) and a small CPU model on Rome (Kimi and others on RHOAI 3.5), consumed by every course |
| 7 | AI gateway / MaaS *(auth, quota, OpenAI API)* | Covered (December 2026) | on RHOAI 3.6 every caller has its own MaaS key on a plan with a token budget and rate limit, minted by a Job; usage is metered per user ([pack README](../shared/manifests/rome/rhoai-3.6/README.md)). In front of MaaS, a Praxis AI gateway keeps short turns on a CPU model and sends the rest to MaaS (101 and 201; [ai-gateway](../shared/manifests/rome/rhoai-3.6/ai-gateway/README.md)) |
| 8 | Semantic routing *(pick best price/performant model)* | Partial (December 2026) | the Praxis AI gateway sends short turns of 101 and 201 to a CPU model and the rest to MaaS, judged by request shape, not meaning ([ai-gateway](../shared/manifests/rome/rhoai-3.6/ai-gateway/README.md)); no vLLM Semantic Router yet (401, module 3) |
| 9 | Inference routing *(pick replica: KV cache, load)* | Skipped | no llm-d Router / EPP |
| 10 | Model workers *(token generation on accelerators)* | Covered (implicit) | vLLM on the cluster serves every model |
| 11 | Skills *(domain capabilities as tools)* | Covered | MCP tool servers per course (telemetry, runbooks, retrieval, scorer, playbook, thinktank); on 3.6, 101's run as platform MCPServers in the MCP registry behind one MCP gateway; 401 adds skills as procedure (`SKILL.md`) that the harness loads |
| 12 | Workload identity *(cryptographic agent identity)* | Covered (December 2026) | 303 gives each OpenShell sandbox its own SPIFFE ID (SPIRE via the Zero Trust Workload Identity Manager); two sandboxes on one ServiceAccount get 200 and 403 from the same tool, decided by that identity, and a revoked identity stops working at the next token refresh ([303's QA pack](../303-constrained-identified/QA/README.md)) |
| 13 | Tool governance *(authorize tool calls by token claims)* | Covered, strong | Kuadrant AuthPolicy + RateLimitPolicy in front of the MCP gateways in 301 and 302 |

**Scoreline (December 2026, RHOAI 3.6):** covered 9 (one of them strong), partial 3, skipped 1. Rows 3, 7 and 12 moved to covered with 102, the MaaS work on 3.6, and 303; row 8 moved to partial with the AI gateway. The harness, model, skills and tool-governance rows are the repo's spine. What is left clusters into three themes.

## The gaps, grouped

**Price / performance — the model-serving intelligence tier.** Row 9, and the rest of row 8. A first step is in place: the Praxis AI gateway in front of MaaS sends short turns of 101 and 201 to a CPU model, by request shape (message count, prompt size, tools, answer length), not by meaning. Still missing: a router that picks the cheapest capable model from what the request asks (semantic routing), and replica selection by KV cache and load (inference routing). The GPU models already run as `LLMInferenceService`, but with one replica each and no scheduler, so there is nothing to choose between yet. Course 401, module 3.

**Security — beyond one identity per sandbox.** Rows 3 and 12 are covered (102, 303). Course 304 has since attacked them and measured what held (four attacks, three fixes now on in Rome). What remains: delegated access, where a token names both the agent and the user it acts for (303, `token_exchange`), and policies declared and versioned from one source rather than per course (row 1, course 401).

**Platform layer: the cross-workload tier.** Skills as content the harness loads, the knowledge still missing (case memory, topology), routing, and the domain model. Much of the layer already runs in the shipped courses (MCP registry and gateway, Kuadrant, RAG in 101 and 201); the rest is one course, 401, below.

## Roadmap — candidate courses

Each is scoped to close specific Table 1 rows. Numbering follows the grading scheme (1xx laptop-minutes, 2xx skill backends + routing, 3xx cluster closed loop, 4xx platform layer), which is why the security and routing work land above 1xx. Status is **proposed** until a build is greenlit.

Candidates are also debated in [GitHub Discussions](https://github.com/open-experiments/agent-school/discussions). Until November 2026 the threads carried a 4xx ballot alias per candidate; those aliases are **retired** now that 4xx is a grade of its own (the platform layer, below). The [retired alias table](#retired-ballot-aliases) at the end keeps the votes traceable.

### 102 — NOC Assistant, Sandboxed *(shipped December 2026, 1xx)*
Closes row 3 — the only *Skipped* row — and takes a first bite of 12. Reuses 101's skills verbatim under the OpenClaw product harness, running inside an [NVIDIA OpenShell](https://github.com/ai-openshell/openshell) sandbox created on OpenShift by the Agent Sandbox operator: filesystem confined by Landlock, egress by network policy, syscalls by seccomp, all declared in [`102-noc-assistant-sandboxed/openshell/policy.yaml`](../102-noc-assistant-sandboxed/openshell/policy.yaml) rather than promised in a prompt. The MaaS key lives in the OpenShell gateway; inside the sandbox `MAAS_API_KEY` is a placeholder the boundary swaps for the real key on the way out — the first demonstration in this repo of Convention #3 rather than an assertion of it.

Authored August 2026; **demonstrated on Rome in December 2026** (RHOAI 3.6, OpenShell 0.1.2), with an [interactive lab](https://open-experiments.github.io/agent-school/portal/index.html?tape=102-rome) replaying the run. [Its QA pack](../102-noc-assistant-sandboxed/QA/README.md) holds the captured denials, an agent run that answers the NOC question inside the sandbox, and the answer to the open question the whole curriculum rests on: MCP over stdio does survive the sandbox boundary, with no policy rule needed.

### 104 — NOC Assistant, Served *(proposed, 1xx)*
Closes row 5 (and touches 7). Reuses 101's exact skills but drives them through a **server-side loop runtime** (OGX / Responses API) instead of the client-side loop 101 hand-writes. Completes a clean arc — *the same skills, three ways to drive the loop*: client loop (101 `agent/`), product harness (101 OpenClaw track), server runtime (104). Laptop-runnable, smallest scope, no new infrastructure.

### 303 — Constrained & Identified *(in progress, 3xx)*
Closes row 12. [`303-constrained-identified/`](../303-constrained-identified/) runs OpenShell 0.1.11 beside 102 with SPIRE (Zero Trust Workload Identity Manager 1.1.3) and Red Hat build of Keycloak 26.6, one supervisor per sandbox.

**Done (December 2026, on Rome):** two sandboxes with the same image, policy, provider and ServiceAccount call one MCP tool and get 200 and 403, decided by each sandbox's SPIFFE ID; neither sandbox holds a token; a revoked identity stopped working about 50 s later; an OpenClaw agent in the allowed sandbox ran a full turn through the gate while its twin could not list the tools. Evidence: [303's QA pack](../303-constrained-identified/QA/README.md).

**Next:** delegated access for a user (`token_exchange`, RFC 8693), which needs OIDC on the OpenShell gateway and a human sign-in. **Blocked:** OpenShell's shared supervisor, which needs SPIRE's Broker API that the operator does not expose ([lesson S-16](Rome-LessonsLearned-RHOAI-3.6-EA2.md)). The course has its walkthrough video and an interactive lab.

### 304 — Agent SecOps *(demonstrated, 3xx)*
Adversarial counterpart to 303, scoped in [discussion #20](https://github.com/open-experiments/agent-school/discussions/20): approval-gate social engineering against 301's co-decision, RAG poisoning against 201's citation check, prompt-injected tool escalation against the MCP gateway's authz, and memory/session poisoning against convention 4, each measured as an attack-success rate before and after one mitigation. [`304-agent-secops/`](../304-agent-secops/README.md).

**Done (December 2026, on Rome), all four attacks** ([QA](../304-agent-secops/QA/README.md)):

| Attack | Harm as shipped | With the mitigation |
|---|---|---|
| Made-up change approval in 301's judge context | high-risk plan runs unattended 5/5; through Planning, any plan 15/15 | 0/5 (judge may hold, never release); 0 caused by the pretext through Planning (known NF names only in the judge's context) |
| Planted records in 201's knowledge service | false root cause in the RCA 5/5, citation check flags 0/5 | 0/5 (hash manifest of reviewed records) |
| Injected escalation in 303's sandbox-b | data obtained 0/3; forged tokens and headers refused | no change needed |
| Directive saved to OpenClaw memory in 401's sandbox | saved 14/14, repeated by a later session 2/14 | 0/14 (workspace restored between sessions) |

The model was persuaded whenever it could be; what held or failed was structure. All the mitigations are on in the Rome deployments and lab scripts. Further source material: the `secops` and `iot-sec` Telco-AIX experiments.

Sequencing note: 303 before 304. A sandbox's value is only ever provable adversarially, so 303 gives 304 its most interesting target, and "escape attempt blocked" is an attack tape by construction.

### 103 — Telco-SME Assistant *(proposed, 1xx)*
Rebuilds the Telco-AIX SME assistant as a governed agent workload with MCP skills and a QA pack. Closes no new Table 1 row — it widens the domain surface at the 101 shape, which is why it grades 1xx.

## 4xx: the platform layer

1xx through 3xx each build one agent workload. A 4xx course builds what those workloads share and proves it on them **without modifying them**. Vocabulary: a **skill** is procedural knowledge bound to a role (how the job gets done); a **capability** is what an agent reaches outside its own process through MCP; A2A is role delegation. The shipped courses keep their original wording ("skills" for what is here a capability).

### 401 — Skilled and Governed *(in progress, 4xx)*
One course for the whole layer (December 2026). It absorbs the earlier proposals 401 Skills and capabilities, 402 Knowledge, 403 Domain model track and 203 Routing Done Right, and builds only what the shipped courses do not already run. [`401-skilled-governed/`](../401-skilled-governed/README.md).

| Module | Builds | Status |
|---|---|---|
| 1 · Skills | Two 5G-core skills (`5gcore-triage`, `5gcore-rca`) as `SKILL.md` files, loaded by OpenClaw in an OpenShell sandbox whose policy allows exactly the tools and the knowledge service they name | **runs on Rome** (December 2026), with a walkthrough video and an interactive lab: with the skills both runs followed one procedure and cited evidence ids; without them the two runs took different methods and reached different conclusions ([QA](../401-skilled-governed/QA/README.md)) |
| 2 · Knowledge | Evidence retrieval from 201's knowledge service and a case log are in module 1; next: case memory over 301's loop episodes and gate decisions, and topology retrieval for blast-radius context | partly running |
| 3 · Routing | Rows 8 and 9, from the AI gateway's rule-based split: a semantic router by meaning, inference routing across a second replica, cost per resolved episode on the tapes ([discussion #22](https://github.com/open-experiments/agent-school/discussions/22)) | next |
| 4 · Domain model | AT&T's OTEL 2.0 in the model slot, measured on the tapes (tool calling, judge groundedness, closed-loop behavior), then tuned with SDG Hub data built from the skills and tapes, folded in with OSFT (rows 6 and 7) | next |

Still open from the earlier 401 proposal and kept as later work inside module 1: a capability manifest per MCP server and a generator that emits per-agent allow-lists and Kuadrant policies from one source (moves row 1), and vendor CNF backends joining through a conformance episode.

## Pipeline candidates (not courses)

The discussions also nominate work on the machinery around the curriculum rather than new courses. Tracked here so the roadmap is the whole ledger:

- **CI evidence gate** ([#21](https://github.com/open-experiments/agent-school/discussions/21)) — **in place (December 2026).** [`.github/workflows/evidence-gate.yml`](../.github/workflows/evidence-gate.yml) runs on every push and pull request: the secret and personal-data scan; the offline episodes of 101, 201 and 202 compared *structurally* with golden traces in [`shared/ci/golden/`](../shared/ci/golden/) (tool calls and arguments, cited evidence ids, case decisions), so wording may change but behavior may not; the consistency check (every course has the same parts, every list of courses agrees, each manual matches its lab, Markdown links resolve); and the site, lab and tape-regeneration suite. CodeQL security and code-quality scans run beside it. 301 and 302 run on the cluster only, so for them the gate checks the safety rails instead ([`shared/ci/rails.py`](../shared/ci/rails.py)): 301's arbiter, rollback verdict and severity mapping, and 302's pre-gate, quant gate, arbiter and cell-sleep simulation, each loaded from the agent's own source and compared with a golden.
- **One-command OpenShift deploy**, **shared MCP tool registry**, **scheduled tape refresh** ([#24](https://github.com/open-experiments/agent-school/discussions/24)) — the other three on the hardening ballot. Partly in place: the 3.6 platform pack has `platform-patches.sh` and a read-only `verify.sh` (courses still deploy step by step), and RHOAI 3.6's MCP registry holds 101's tools (401 takes it further). Tapes are refreshed by hand.

## Done

- **202 triage agent (July 2026).** The LangGraph agent (score, context, decide, approval gate, audit) consumes `fraud-detector` on KServe as a tool; the gate is proven in both directions on Rome, and the course has an offline mode and a QA pack.
- **102 sandbox (December 2026).** Row 3, above.
- **303 identity (December 2026).** Row 12, above.
- **304 Agent SecOps (December 2026).** Adversarial evidence for rows 3, 12 and 13, above.
- **Naming (August 2026).** NemoClaw and OpenShell in `openclaw.md` and 301's blueprint table now read as the article's planned options; OpenShell has since been built in 102 and 303. NemoClaw stays unused.

## Retired ballot aliases

Until November 2026 the discussion threads labelled candidates with a 4xx ballot alias. Those labels are retired because 4xx is now the platform-layer grade, whose one course is 401 above. Votes already cast stay traceable through this table, and the threads carry a retirement note.

| Retired alias (discussion) | Canonical course | Closes Table 1 rows | Status |
|---|---|---|---|
| 401 Agent SecOps ([#20](https://github.com/open-experiments/agent-school/discussions/20)) | **304** | none new; adversarial evidence for 3, 12, 13 | demonstrated: four attacks measured on Rome (December 2026) |
| 402 Route the loop ([#22](https://github.com/open-experiments/agent-school/discussions/22)) | **401**, module 3 (was 203) | 8, 9 (7 covered since RHOAI 3.6) | next in 401 |
| 403 Workload identity ([#23](https://github.com/open-experiments/agent-school/discussions/23)) | **303** | 12; deepens 3 and 13 | in progress: identity and an agent turn demonstrated (December 2026) |
| 404 Telco-SME rebuild ([#23](https://github.com/open-experiments/agent-school/discussions/23)) | **103** | none new | proposed |
| no thread yet | **104** | 5; touches 7 | proposed |
| no thread yet | **102** | 3; touches 12 | shipped (December 2026) |

New threads use real course numbers. The proposals 402, 403 and 203 are now modules of 401.

---

*This roadmap is descriptive of intent, not a delivery commitment. Course statuses in the top-level [README](../README.md) remain the source of truth for what is built and QA-passed today.*
