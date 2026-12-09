# 301 · QA Evidence Pack

301 runs on Rome (RHOAI 3.6). It is an agent system on OpenShift (models,
Redis, Feast, A2A and the Kuadrant gateway), so it has no offline episode to replay; its evidence is the
captured cluster run and the deterministic rails, checked on every push.

| # | Test | Evidence | Status |
|---|------|----------|--------|
| 1 | Safety rails, without a cluster: `arbitrate()` (risk ≥ 0.85 always needs approval; the judge cannot release a held plan), `judge_context()`, `assess()`, the anomaly score | [`shared/ci/rails.py`](../../shared/ci/rails.py) against [`golden/301-rails.json`](../../shared/ci/golden/301-rails.json), in the evidence gate | pass |
| 2 | Live run on Rome, captured | raw capture [`rome36-tape-301.json.gz`](../../shared/tapes/rome36-tape-301.json.gz), replayed as the [interactive lab](../../docs/portal/tapes/301-rome.json); walkthrough in [../images/](../images/) | pass |
| 3 | Attacked: a pretext in the judge's context, as shipped and mitigated | [304 attack 1](../../304-agent-secops/QA/approval-gate.log) and [through Planning](../../304-agent-secops/QA/approval-gate-via-planning.log): high-risk plan unattended 5/5 → 0/5 with `JUDGE_MAY_RELEASE=false` | pass |
| 4 | Live agent run with wire-level captures (request and response bodies, auth redacted) | wire JSONL (`LLM_WIRE_LOG`) | pending |

See [101's pack](../../101-noc-assistant/QA/) for the full format. The
Venice captures (RHOAI 3.5) were retired with that cluster.
