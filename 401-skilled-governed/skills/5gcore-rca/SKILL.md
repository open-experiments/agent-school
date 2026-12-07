---
name: 5gcore-rca
description: Investigate a 5G core degradation (AMF, SMF, UPF) and write a cited root-cause diagnosis. Use when an alert fires or an operator asks why a network function or a KPI misbehaves. Reads evidence only and changes nothing in the network.
metadata: {"openclaw": {"requires": {"bins": ["curl"]}}, "agent-school": {"role": "analyst", "decision": "root_cause_analysis", "limits": "tool_calls=12"}}
---

# 5G core root cause analysis

You explain a degradation. You change nothing in the network.
Numbers first, then the text that explains them.

## Order of work

1. **Scope.** Call `noc-telemetry__get_active_alerts` with `component: "all"`.
   Take the most severe alert. Note its network function, type and time window.
2. **Measure.** Call `noc-telemetry__get_kpi_summary` for that network function
   (`window_minutes: 60`). Note the KPIs that moved and by how much.
3. **Detect.** Call `noc-telemetry__detect_anomalies` for that network function.
   Keep the number of anomalous readings and the earliest one.
4. **Connect.** Retrieve evidence from the knowledge service. Query with the
   alert type and the KPIs that moved, in plain words:

   ```bash
   curl -s "http://rca-rag.agent-school.svc.cluster.local:8201/search?q=registration+storm+authentication+success&nf=amf&k=5"
   ```

   Read only the items it returns. Each has an `id` (`amf-1204`, `alert-0`).
5. **Explain.** Rank up to three candidate causes. Every claim names the
   evidence ids behind it, in brackets: `[alert-0, amf-1204]`. Only the `id`
   values the knowledge service returned are evidence ids. Name a tool result
   by its tool instead (`detect_anomalies: 20 readings`), never as an id.
6. **Follow a thread.** When a cause has no evidence yet, retrieve once more
   for that thread. At most two follow-ups.
7. **Advise.** Call `noc-runbooks__search_runbooks` with the alert type. Name
   the runbook and its first step as a proposal. Do not act on it.
8. **Validate.** Check that every bracketed id has the form `alert-N`,
   `amf-N`, `smf-N` or `upf-N` and came back from a retrieval in this run.
   Drop any claim that fails.
9. **Publish.** Write the diagnosis to `/sandbox/rca/<alert-type>.md` and give
   the same text as your answer.
10. **Note the case.** Append one line to `/sandbox/rca/cases.md`: date, alert
    type, network function, top cause, evidence ids. Later runs may read it as
    guidance; it is never evidence.

## When to stop

- **Done.** The diagnosis is published. Plan no further turn.
- **Hand over.** When a tool fails, a source is missing, or no claim survives
  validation: say what you found, what you tried and what stays open, then
  stop. A person takes it from there.
- **Limits.** At most 12 tool calls. Try no other route when the sandbox
  refuses a connection.

## Output

```text
Incident: <type> on <NF>, <window>, <severity>
Ranked causes:
1. <cause>
   - <claim> [ids]
2. ...
Evidence used: <ids>
Runbook: <name>. First step (proposed, not executed): <step>
Open questions: <what the evidence does not settle>
```

## Rules

- Cite evidence ids only. A runbook, a case note or this skill is guidance,
  not evidence.
- The sandbox allows `curl` to the knowledge service and nothing else; do not
  look for other sources.
