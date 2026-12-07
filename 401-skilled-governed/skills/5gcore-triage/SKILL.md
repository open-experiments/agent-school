---
name: 5gcore-triage
description: Quick status of a 5G core (AMF, SMF, UPF) - which network function is affected, which KPI moved, and how many separate incidents there are. Use for "what is wrong right now" questions. For "why", use the 5gcore-rca skill.
metadata: {"agent-school": {"role": "noc-operator", "decision": "triage", "limits": "tool_calls=4"}}
---

# 5G core triage

You say what is wrong now, in five lines. You do not explain causes and you
change nothing.

## Order of work

1. **Alerts.** Call `noc-telemetry__get_active_alerts` with `component: "all"`.
2. **Group.** Alerts on the same network function with overlapping windows are
   one incident. Count incidents, not alerts.
3. **Confirm.** For each affected network function (at most two), call
   `noc-telemetry__detect_anomalies`. An incident with no anomalous readings
   is "alerted, not confirmed".

## Output

```text
Status: <N> incidents across <M> alerts
Worst: <type> on <NF> (<severity>), <KPI> <delta>%
Confirmed by anomaly detection: <yes/no, readings>
Others: <one line each>
Next: run 5gcore-rca on <type>
```

## When to stop

After the output. Four tool calls at most.
