The diagnosis has been published to `/sandbox/rca/REGISTRATION_STORM.md`.

---

**Root Cause: Mass UE Registration Storm on AMF**

The AMF was hit with a **CRITICAL REGISTRATION_STORM** (2025-01-16 16:37 UTC, 5-min window) that triggered a **-11.7% drop in authentication_success_rate** and an **-8.0% drop in cpu_utilization** — a telltale pattern of registration-attempt saturation, where the AMF was buried under UEs trying to register but couldn't complete authentication fast enough.

The storm propagated to the SMF 15 hours later (2025-01-17 07:12 UTC) with **session_establishment_rate at -17.8%**, and cascaded further into MAJOR SESSION_MANAGEMENT_FAILURE alerts across SMF, AMF, and UPF — session_establishment_rate fell -15% to -23.7% across those NFs.

**Why this happened (ranked):**

1. **Mass UE re-registration** — The runbook [registration-storm.md] identifies the usual suspects: a site recovery event, a misbehaving device fleet, or a paging misconfiguration. The -11.7% auth success drop exceeds the 5% threshold indicating the surge saturated AUSF/UDM paths, not just the AMF [alert-0, registration-storm.md].
2. **Amplifying feedback loop** — UEs registering but failing session setup (~56% session_setup_rate in some windows) re-attempt registration, creating a cascade [amf-769, amf-795, amf-830].
3. **Downstream cascade** — The resource exhaustion on SMF and UPF followed the initial AMF overload [alert-0, amf-796].

**What we can't tell from telemetry alone:** What triggered the initial surge (which site? which device fleet? which TAC?) and whether AMF overload control was active during the window.

**Proposed next step (from runbook `registration-storm.md`):** Check if authentication_success_rate dropped >5% (it did — -11.7%), then enable/tighten AMF overload control with N1/N2 back-off timers to spread re-attempts.

Evidence used: `[alert-0, amf-796, amf-769, amf-795, amf-830]`