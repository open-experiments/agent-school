# 302 · QA Evidence Pack

302 runs on Rome (RHOAI 3.6). It is an agent system on OpenShift (models,
Llama Stack, Kueue and the Kuadrant gateway), so it has no offline episode to replay; its evidence is the
captured cluster run and the deterministic rails, checked on every push.

| # | Test | Evidence | Status |
|---|------|----------|--------|
| 1 | Safety rails, without a cluster: `pre_gate()` (never sleep more than half the cells), `quant_gate()`, `arbitrate()` (dropped traffic over 2 % always rejected), `simulate()` | [`shared/ci/rails.py`](../../shared/ci/rails.py) against [`golden/302-rails.json`](../../shared/ci/golden/302-rails.json), in the evidence gate | pass |
| 2 | Live run on Rome, captured | raw capture [`rome36-tape-302.json.gz`](../../shared/tapes/rome36-tape-302.json.gz), replayed as the [interactive lab](../../docs/portal/tapes/302-rome.json); walkthrough in [../images/](../images/) | pass |
| 3 | Live agent run with wire-level captures (request and response bodies, auth redacted) | wire JSONL (`LLM_WIRE_LOG`) | pending |

See [101's pack](../../101-noc-assistant/QA/) for the full format. The
Venice captures (RHOAI 3.5) were retired with that cluster.
