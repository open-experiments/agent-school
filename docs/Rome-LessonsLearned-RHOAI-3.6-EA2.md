# Rome — RHOAI 3.6.0-ea.2 Lessons Learned

Continues `Rome-LessonsLearned-RHOAI-EA.md` (3.5). Each entry: symptom, cause,
fix. Manifests are in `shared/manifests/rome/rhoai-3.6/`.

## Supersedes EA-1: Authorino TLS is ON again

**Symptom.** With the 3.5 workaround (Authorino listener TLS off), every call
to `/maas-api/*` returned HTTP 500 and Gen AI studio → API keys failed with
"invalid character 'I'".
**Cause.** MaaS's gateway gets an EnvoyFilter from odh-model-controller
(`maas-default-gateway-authn-ssl`) that speaks TLS to Authorino. Other
gateways get Kuadrant's plaintext cluster. One listener cannot serve both.
**Fix.** Apply the same TLS cluster patch to `netops-gateway` and
`openshift-ai-inference` (`authorino-tls.yaml`), then turn listener TLS on.
The patch uses `ADD` at priority -1, so it lands before Kuadrant's own
cluster; the `MERGE` attempt recorded under EA-1 is the one that did not work.

## P-1 — LLMInferenceService needs a Gateway it does not create

**Symptom.** "non-existent Gateway openshift-ingress/openshift-ai-inference".
**Fix.** Create it (`gateways.yaml`).

## P-2 — Gateways never Programmed on SNO

**Symptom.** `Programmed=False, AddressNotAssigned`; LLMInferenceService
"Gateways are not ready"; MaaS wizard "No Gateways found".
**Cause.** No LoadBalancer on single-node bare metal.
**Fix.** Annotate the Gateway `networking.istio.io/service-type: ClusterIP`.

## P-3 — MaaS chat returns 500 while /v1/models works

**Symptom.** 10-second timeout, gateway log `ext_proc_error_gRPC_error_14`.
**Cause.** The operator's `payload-processing` NetworkPolicy only admits
`data-science-gateway`; `payload-pre-processing` has no policy at all.
**Fix.** `networkpolicies.yaml` (additive; operator policy untouched).

## P-4 — MaaSModelRef "no AITenant found for any gateway"

**Cause.** The model's HTTPRoute was attached only to the inference gateway.
**Fix.** List both gateways in `spec.router.gateway.refs`.
Path-based URL works: `/<namespace>/<model>/v1/chat/completions`.

## P-5 — 3.5 → 3.6 adoption leftovers

Operator-managed objects with immutable or duplicated fields (selectors,
Service ports) block reconcile: delete the object and let the operator
recreate it. MLflow: remove the duplicate `MLFLOW_SERVER_ENABLE_JOB_EXECUTION`
env from the CR. Dashboard: hard-reload the browser after the MLflow
migration or the Experiments / Prompts pages keep saying "unavailable".

## G-1 — Playground server restarts every few seconds

**Symptom.** Dozens of `lsd-genai-playground-*` pods and ReplicaSets, dialog
stuck on "Creating playground".
**Cause.** The OGX operator auto-includes `odh-trusted-ca-bundle` and
concatenates its two keys in map order, which is random. The generated CA
bundle ConfigMap changes on every reconcile, the change triggers the next
reconcile, and each change rolls the Deployment.
**Fix (workaround).** One single-key bundle and hide the two-key one from the
operator:

```bash
N=agent-school
{ oc -n $N get cm odh-trusted-ca-bundle -o jsonpath='{.data.ca-bundle\.crt}'; echo
  oc -n $N get cm odh-trusted-ca-bundle -o jsonpath='{.data.odh-ca-bundle\.crt}'; echo
  oc -n $N get cm ogx-router-ca-bundle  -o jsonpath='{.data.ca-bundle\.crt}'; } > /tmp/trust.crt
oc -n $N create configmap genai-playground-trust --from-file=ca-bundle.crt=/tmp/trust.crt
oc -n $N label configmap genai-playground-trust ogx.io/watch=true
oc -n $N patch ogxserver lsd-genai-playground --type json -p \
  '[{"op":"replace","path":"/spec/tls/trust/caCertificates","value":[{"key":"ca-bundle.crt","name":"genai-playground-trust"}]}]'
oc -n $N label configmap odh-trusted-ca-bundle ogx.io/watch-
```

If the dashboard re-adds the label (for example after changing the
Playground's models), remove it again.

## G-2 — Guardrails block every message with a reasoning model

**Symptom.** "Content was flagged by guardrails" on any input.
**Cause.** The NeMo self-check gives the judge 200 tokens. A thinking model
spends them on reasoning and returns empty content (`finish_reason=length`),
which counts as a block. Editing `max_tokens` in the `guardrail-placeholder`
ConfigMap has no effect; the limit comes with the request.
**Fix.** Serve the model with thinking off by default:
`--default-chat-template-kwargs='{"enable_thinking":false}'` (keep the single
quotes inside `VLLM_ADDITIONAL_ARGS`; without them the shell strips the JSON
quotes and vLLM exits with "invalid loads value").

## G-3 — The Playground owns the ConfigMap name `llama-stack-config`

**Symptom.** "configmaps llama-stack-config already exists" on *Add to
playground* in a project that runs course 302's hand-rolled Llama Stack.
**Fix.** 302 now uses `llama-stack-config-302`.

## G-4 — MCP servers for the Playground

Servers are listed from ConfigMap `gen-ai-aa-mcp-servers` in
`redhat-ods-applications` (key = display name, value = JSON with `url`,
`description`, `transport`). In the Playground a server must be connected
**and ticked**; otherwise the model answers with invented tool output.

## C-1 — Courses still pointed at the model that was stopped

After the move to one-GPU Qwen, every course overlay still named the Kimi
endpoint, so agent Jobs had no model. All overlays now use the Qwen
in-cluster URL. Places the model is named, all of which must change together:

| Where | Used by |
|---|---|
| Secret `llm-credentials` in `agent-school` | 101, 201, 301 diagnostic and planning agents |
| Secret `llm-credentials` in `think-tank` | 301 think-tank (separate namespace, easy to miss) |
| `302-energy-optimizer/agent/run.yaml` (`model_id`) + `VLLM_URL` on `llama-stack` | Llama Stack for 301 judges and 302 |
| `LS_MODEL` on `judge-agent`, `plan-judge-agent`, `job-optimize` | 301 and 302 judges, 302 optimizer |

**Silent failure to watch for.** With the think-tank still on the dead
endpoint, Planning returned an empty plan (`steps: []`, co-decision `noop`)
and `smoke-loop` and the drill still exited 0. A passing 301 smoke job is not
proof of a working loop: check that the drill's plan has steps and that
`CODECISION` shows `scored_steps` greater than 0.

## Open

- 201 and 202 not re-run on 3.6.
- The 101 image on Rome predates the `mlflow` requirement (Job logs
  "mlflow disabled"); rebuild it to get traces.
- A from-scratch 3.6 base install has not been walked through; Rome's 3.6 is
  a reinstall over the 3.5 base. `verify.sh` passes on Rome (27 checks,
  2026-12-02); `platform-patches.sh` is written from the applied commands and
  has not been run end to end yet.
- OpenShell / agent sandboxes (course 102) not exercised yet.
- MaaS usage views need metrics in the DSCI monitoring stack.
