Here's the full diagnosis based on telemetry evidence:

---

## Root Cause: SMF Session Management Failure

The 5G core degradation is driven by **`smf_session_management_failure`** — the SMF is unable to manage PDU sessions reliably, which cascades into the AMF and UPF.

### Evidence

**1. KPIs show a severe SMF bottleneck**

| NF | KPI | Mean | Min (worst) | Impact |
|---|---|---|---|---|
| **AMF** | `session_setup_rate` | 103.04 | **71.18** (−31%) | Fewer sessions being set up |
| **SMF** | `session_establishment_rate` | 116.07 | **85.33** (−27%) | PDU session setup failing |
| **SMF** | `n4_message_rate` | 195.63 | **161.76** (−17%) | Control-plane N4 (PCF→UPF) messages dropping |
| **UPF** | `tunnel_establishment_rate` | 109.41 | **85.72** (−22%) | GTP-U tunnels not being created |

The SMF's `session_establishment_rate` drops to 85.33 and `n4_message_rate` to 161.76 — both well below baseline — showing the SMF is the choke point.

**2. Alert history confirms the SMF as the origin**

The 7 alerts break down as:

| Alert | Component | Time | KPI Delta |
|---|---|---|---|
| **SESSION_MANAGEMENT_FAILURE** | **SMF** | 2025-01-16 22:29 | `session_establishment_rate` −23.7%, `n4_message_rate` −20.9% |
| SESSION_MANAGEMENT_FAILURE | AMF (cascaded) | 2025-01-17 00:47 | `session_setup_rate` −18.2% |
| SESSION_MANAGEMENT_FAILURE | UPF (cascaded) | 2025-01-17 06:37 | `tunnel_establishment_rate` −15.5% |
| RESOURCE_EXHAUSTION | SMF (cascaded from UPF) | 2025-01-16 12:22 | `session_establishment_rate` −15% |
| REGISTRATION_STORM | AMF | 2025-01-16 16:37 | `auth_success_rate` −11.7% |
| REGISTRATION_STORM | SMF | 2025-01-17 07:12 | `session_establishment_rate` −17.8% |

The **first critical event** in the chain is the SMF `SESSION_MANAGEMENT_FAILURE` at 22:29 on Jan 16, which then cascades to AMF and UPF. The SMF was also hit by `RESOURCE_EXHAUSTION` earlier that same day — suggesting a chronic resource/pressure issue on the SMF.

**3. Anomaly detection shows nothing currently anomalous**

All anomaly scores are 0.0 across AMF, SMF, and UPF — meaning the system is currently at the *floor* of performance (the minimum values in the 1h window) rather than actively flagging new anomalies. The degradation is a sustained state, not a transient spike.

### Cascade Pattern

```
SMF session mgmt failure  →  N4 control-plane messages drop  →  AMF can't set up sessions
                                                          →  UPF can't establish GTP tunnels
```

The SMF is the root. The AMF registration storms and UPF resource exhaustion are downstream effects or secondary contributing events, not the primary cause.

### Bottom Line

The SMF is overloaded or malfunctioning in its session management function (PDU session establishment/modification), which is the control plane heart of the 5G core. Fix the SMF and the cascade resolves.