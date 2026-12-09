# Course 303 Execution Manual: Constrained and Identified

A step-by-step guide for giving each OpenShell sandbox its own cryptographic identity on Red Hat OpenShift AI 3.6, and letting a tool gateway authorize by it. Background and the picture are in the [course README](./README.md); the captured evidence is in [QA/](./QA/README.md).

Every step has three parts: **Why** explains what the step is for, **Do** gives the exact action, and **Expect** gives the success signal. Run every command from `303-constrained-identified/deploy/ocp/rome/`.

## Just look at it (no deployment needed)

| What | Where |
|---|---|
| The whole course, replayed | Course site, 303 card, **Open interactive lab** (recorded on Rome, RHOAI 3.6) |
| The two sandboxes | RHOAI dashboard, AI hub, Agents: `sbx-a` and `sbx-b` (project `openshell-303`) |
| Who may call the tool | AuthPolicy `noc-telemetry-by-sandbox` in `tools-303` |
| Every lab's transcript | ConfigMaps `lab303-evidence`, `lab303-revocation-evidence`, `lab303-agent-evidence` in `openshell-303`; copies in [QA/](./QA/README.md) |

## What you will build

![Two sandboxes, one image and one policy, told apart by SPIFFE identity at the tool gateway](./images/architecture.png)

Two sandboxes that differ only in their identity. SPIRE issues each one a SPIFFE ID, Keycloak trades it for a short-lived token, OpenShell's supervisor injects the token, and a Kuadrant AuthPolicy lets `sandbox-a` reach 101's telemetry tool and refuses `sandbox-b`. The agent never holds a credential, and the decision never consults the model.

## How a sandbox gets an identity

```mermaid
sequenceDiagram
  participant AG as Agent pod (sbx-a)
  participant SV as Supervisor pod (sbx-a)
  participant SP as SPIRE agent
  participant KC as Keycloak (realm agents)
  participant GW as Tools gateway (AuthPolicy)
  AG->>SV: MCP request, no Authorization header
  SV->>SP: Workload API: JWT-SVID, aud = realm issuer
  SP-->>SV: spiffe://rome.narlabs.io/ns/openshell-303/sandbox/default--sbx-a
  SV->>KC: client_credentials, client_assertion = SVID (jwt-spiffe)
  KC-->>SV: access token, azp = sandbox-a (5 min)
  SV->>GW: same request + Authorization: Bearer token
  GW-->>AG: 200 for sandbox-a, 403 for any other client
```

## Prerequisites (verify before you start)

1. Course 102's Agent Sandbox operator (its Step 1) and 101's `noc-telemetry` MCP server in `agent-school`.
2. Cluster-admin for Steps 1 to 4; `helm` 3 or newer on your machine.
3. **Your node names resolve in DNS.** The SPIRE agent reaches the kubelet by node name. If the name is not in DNS (single-node clusters often use a MAC-address hostname), add an A record `<node-name>.<cluster-domain-parent>` for the node IP before Step 1 (lesson S-11).
4. Rome's Authorino listener runs on TLS (`shared/manifests/rome/rhoai-3.6/authorino-tls.yaml`); Step 4 adds the matching patch for the new gateway.

## Step 1: The identity issuer

**Why:** SPIRE attests a workload (which pod, which namespace, which labels) before it issues a short-lived identity document, an SVID. Red Hat ships SPIRE on OpenShift as the Zero Trust Workload Identity Manager. Its operator runs a SPIRE server, an agent on every node, the SPIFFE CSI driver that hands pods the Workload API socket, and an OIDC discovery endpoint. The federation bundle endpoint is switched on because Keycloak verifies SVIDs against it in Step 2.

**Do:**

```
oc apply -f 00-ztwim-operator.yaml
oc -n zero-trust-workload-identity-manager get csv -w     # until zero-trust-workload-identity-manager.v1.1.3 Succeeded
oc apply -f 01-ztwim-operands.yaml
```

**Expect:** in `zero-trust-workload-identity-manager`, `spire-server-0`, `spire-agent-*`, `spire-spiffe-csi-driver-*` and the OIDC discovery provider are Running and Ready, and `https://oidc-discovery.apps.rome.narlabs.io/.well-known/openid-configuration` returns the issuer. The agent log has no `No identity issued` lines.

## Step 2: The token endpoint

**Why:** OpenShell's supervisor does not put an SVID on the wire itself. It trades the SVID at an OAuth2 token endpoint that accepts SPIFFE client assertions, then injects the returned token. Red Hat build of Keycloak 26.6 does this with a SPIFFE identity provider (a preview feature) and one client per workload, bound to the workload's SPIFFE ID. The database password is generated in the cluster and never written to a file.

**Do:**

```
oc apply -f 02-keycloak-operator.yaml
oc -n keycloak-303 get csv -w                              # until rhbk-operator Succeeded
oc -n keycloak-303 create secret generic keycloak-db \
  --from-literal=username=keycloak --from-literal=password="$(openssl rand -hex 24)"
oc apply -f 03-keycloak.yaml
oc apply -f 04-keycloak-realm.yaml
# check the path on its own: a pod trades its SVID for a token
oc -n keycloak-303 exec -i keycloak-303-0 -- sh -s spiffe-probe \
  spiffe://rome.narlabs.io/ns/keycloak-303/sa/spiffe-probe < kc-client.sh
oc apply -f 90-spiffe-probe.yaml
oc -n keycloak-303 logs spiffe-probe -c exchange
```

**Expect:** `keycloak-303-0` Ready, the realm import `Done=True`, and the probe prints `PROBE_OK` with a token whose `azp` is `spiffe-probe`. Delete the probe pod afterwards.

## Step 3: The sandbox runtime and one ID per sandbox

**Why:** a second OpenShell gateway, 0.1.11, runs beside 102's 0.1.2 so 102 stays as recorded. One setting makes it SPIFFE-aware: the Kubernetes driver mounts the Workload API socket into each supervisor pod. The `ClusterSPIFFEID` gives each supervisor the ID `.../ns/openshell-303/sandbox/<Sandbox name>`, from the pod's owner, so the Keycloak clients can be created before the sandboxes exist. The agent's own pod is not selected: it must never be able to prove it is the sandbox.

**Do:**

```
helm upgrade --install openshell oci://quay.io/ai-openshell/charts/openshell \
  --version 0.1.11 -n openshell-303 --create-namespace -f 05-openshell-303-values.yaml --wait
oc apply -f 06-sandbox-spiffeid.yaml
for s in a b; do
  oc -n keycloak-303 exec -i keycloak-303-0 -- sh -s sandbox-$s \
    spiffe://rome.narlabs.io/ns/openshell-303/sandbox/default--sbx-$s < kc-client.sh
done
```

**Expect:** `openshell-0` Running in `openshell-303` (no extra SCC granted), the `ClusterSPIFFEID` `openshell-303-sandboxes` with no render failures, and `created client sandbox-a` / `sandbox-b`.

## Step 4: The tool route, keyed on identity

**Why:** the gateway is the policy enforcement point, as in 301, but the rule names a sandbox's Keycloak client instead of a ServiceAccount. Authorino verifies the token against the realm's keys on the in-cluster service and allows `azp = sandbox-a` only. The route reaches 101's `noc-telemetry` through a `ReferenceGrant` scoped to that one Service; the existing MCP gateway is not touched.

**Do:**

```
oc apply -f 08-tools-gateway.yaml
oc -n tools-303 get authpolicy noc-telemetry-by-sandbox -o jsonpath='{.status.conditions[*].type}'
```

**Expect:** the AuthPolicy is `Accepted` and `Enforced`, and the gateway pod is Running. (`PROGRAMMED False` only means no external load balancer address; in-cluster traffic uses the Service.)

## Step 5: Allow one sandbox, refuse its twin

**Why:** this is the claim, made with evidence. Two sandboxes differ only in their SPIFFE IDs. The provider has no stored credential at all (`--runtime-credentials`): its one credential is a token grant.

**Do:**

```
oc apply -f 07-lab-rbac.yaml
oc apply -f 09-lab-identity-job.yaml
oc -n openshell-303 wait --for=condition=complete job/lab303 --timeout=900s
oc -n openshell-303 logs job/lab303
```

**Expect:** `### 1` HTTP 401 with no token; `### 4` sbx-a HTTP 200 with the MCP `initialize` result; `### 5` sbx-b HTTP 403; `### 6` zero token variables and no SPIFFE socket in either agent pod, and `spiffe-workload-api` only on the supervisor pods; `### 7` a `token_grant` event for each call.

## Step 6: Revoke and time it

**Why:** an identity you cannot take back is a liability. The supervisor caches each token (`cache_ttl: 60s` in the profile), so revocation reaches the tool at the next refresh, not instantly.

**Do:** start the watcher, and once it shows a few `HTTP 200` lines, disable the client; re-enable it afterwards.

```
oc apply -f 10-lab-revocation-job.yaml
oc -n openshell-303 logs -f job/lab303-revoke          # wait for a few HTTP 200
oc -n keycloak-303 exec -i keycloak-303-0 -- sh -s sandbox-a false < kc-client-enabled.sh
# ... after HTTP 502 appears:
oc -n keycloak-303 exec -i keycloak-303-0 -- sh -s sandbox-a true < kc-client-enabled.sh
```

**Expect:** HTTP 200 continues until the cached token is due, then HTTP 502: the boundary log shows `token service rejected the grant ... upstream_http_status=401` and the request `DENIED`, never forwarded without a token. On Rome the gap was 50 seconds.

## Step 7: An agent turn through the identity gate

**Why:** steps 5 and 6 use `curl`. This step runs 102's OpenClaw agent in both sandboxes, with no `Authorization` header anywhere in its config: the supervisor injects the model key (as in 102) and the tool token (as in step 5).

**Do:** `11` lets `openshell-303` pull 102's agent image; `12` needs the `maas-key` secret in `openshell-303` (create it as in 102, without printing the key).

```
oc apply -f 11-agent-image-access.yaml
oc apply -f 12-lab-agent-job.yaml
oc -n openshell-303 wait --for=condition=complete job/lab303-agent --timeout=900s
oc -n openshell-303 logs job/lab303-agent
```

**Expect:** `### 3a` sbx-a discovers `noc-telemetry: 3 tools`; `### 3b` sbx-b's discovery fails (the gateway refuses its token); `### 4` the turn in sbx-a returns `rc=0`, calls the three tools, and answers; `### 5` sbx-a's model key is the `openshell:resolve...` placeholder, with 0 real keys and 0 token variables; `### 6` the boundary log shows `node` allowed to the MaaS gateway and the tools gateway, each under its provider's policy.

## Troubleshooting

- SPIRE agent log `lookup <node-name>: no such host`, and every pod gets `no identity issued`: the node name is not in DNS (Prerequisite 3).
- A new pod's first SVID request fails with `no identity issued`, a later one works: its registration entry reaches the agent a few seconds after the pod starts. Retry; OpenShell's supervisor does.
- The OpenShell 0.1.11 gateway pod is forbidden by SCC (`runAsUser: 1000`): keep the `podSecurityContext` / `securityContext` nulls in `05-openshell-303-values.yaml`. Do not grant `anyuid`.
- Every call to the tool route returns HTTP 500, even with no token: the gateway is missing the Authorino TLS patch at the end of `08-tools-gateway.yaml`.
- Sandbox pods stay in `ImagePullBackOff` on `openshell/noc-sandbox`: apply `11-agent-image-access.yaml` (the image lives in the `openshell` namespace).
- A sandbox call returns HTTP 502: the token grant failed. Check the Keycloak client exists and is enabled, and that its `jwt.credential.sub` matches the sandbox's SPIFFE ID exactly.

## Cleanup

```
helm uninstall openshell -n openshell-303
oc delete ns openshell-303 tools-303 keycloak-303
oc -n agent-school delete referencegrant tools-303-to-noc-telemetry
oc delete clusterspiffeid openshell-303-sandboxes
# the identity issuer, if nothing else uses it:
oc delete -f 01-ztwim-operands.yaml && oc delete -f 00-ztwim-operator.yaml
```
