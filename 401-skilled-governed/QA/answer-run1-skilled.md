The diagnosis is complete. Here's the answer:

---

**Incident:** REGISTRATION_STORM on AMF, 2025-01-16 16:37–16:42 UTC, CRITICAL

## Ranked Causes

### 1. UE registration surge saturating AMF + AUSF/UDM paths (PRIMARY)
A surge of UE registration attempts overwhelmed the AMF, causing the authentication path (AUSF/UDM) to become a bottleneck. The AMF's authentication_success_rate dropped by **11.7%** during the event window. CPU actually fell slightly (−8.0%) — likely because the AMF was queuing/throttling requests rather than burning CPU on failed auth calls. The 1-hour KPI window shows registration_rate mean 129.32 (well above baseline) and n1n2_message_rate mean 257.13, confirming high message volume. Snapshot data shows authentication_success_rate dipping to 92.9% and 93.7% in the hours around the window.
- Evidence: `[alert-0, amf-kpi, amf-anomaly, amf-796, amf-830]`

### 2. SMF session establishment cascade
The AMF registration storm propagated downstream to the SMF, which itself fired a CRITICAL REGISTRATION_STORM alert on 2025-01-17 07:12 with session_establishment_rate −17.8%. This matches the runbook's description of AMF surges propagating to SMF session KPIs.
- Evidence: `[alert-1]`

### 3. Secondary session management failures (independent or correlated)
An independent SESSION_MANAGEMENT_FAILURE on SMF showed session_establishment_rate −23.7% and n4_message_rate −20.9%. It may be a separate N4/session-plane issue, or the storm's tail effect. The fact that AMF and UPF also got SESSION_MANAGEMENT_FAILURE alerts suggests a cross-NF cascade rather than a single-point failure.
- Evidence: `[alert-4, alert-5, alert-6]`

## Runbook (proposed, not executed)
**registration-storm.md** — Step 1: Confirm the window by comparing registration_rate and n1n2_message_rate against the pre-alert baseline, then check if authentication_success_rate dropped >5% to confirm AUSF/UDM saturation.

## Open questions
- **What triggered the registration surge?** (site recovery? misbehaving device fleet? paging misconfiguration?) — not answered by available data.
- **Why did SMF show a larger auth impact (−23.7%) than AMF (−11.7%)?** — whether independent or propagated is unclear.
- **UPF RESOURCE_EXHAUSTION causal link** — not established.

Full diagnosis: `/sandbox/rca/REGISTRATION_STORM.md`