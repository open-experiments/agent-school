#!/bin/bash
# RHOAI 3.6 platform switches for Agent School. Safe to re-run.
# Needs: oc logged in as cluster-admin, RHOAI 3.6 operator installed,
# DataScienceCluster "default-dsc" present, Kuadrant/Authorino installed.
set -euo pipefail
APPS_NS=${APPS_NS:-redhat-ods-applications}

server=$(oc whoami --show-server 2>/dev/null) && oc whoami >/dev/null 2>&1 || {
  echo "Not logged in to a cluster (oc points at '${server:-nothing}'). Run oc login first."; exit 1; }
echo "Cluster: $server as $(oc whoami)"

echo "1/5 DataScienceCluster: MaaS + MCP lifecycle operator"
oc patch datasciencecluster default-dsc --type merge -p '{"spec":{"components":{
  "aigateway":{"modelsAsAService":{"managementState":"Managed"}},
  "mcplifecycleoperator":{"managementState":"Managed"}}}}'

echo "2/5 Dashboard feature flags (Gen AI studio, MCP, MaaS, guardrails, prompts)"
FLAGS="genAiStudio agentConfigManagement agentOps agentsCatalog aiAssetCustomEndpoints
externalModels externalVectorStores genAiTracing globalProjectPrompts guardrails
llmGatewayField mcpCatalog mcpRegistry modelAsService modelCapabilities
promptManagement toolCalling vLLMDeploymentOnMaaS"
J=""; for f in $FLAGS; do J="$J\"$f\":true,"; done
oc -n "$APPS_NS" patch odhdashboardconfig odh-dashboard-config --type merge \
  -p "{\"spec\":{\"dashboardConfig\":{${J%,}}}}"

echo "3/5 Gateways as ClusterIP (only when the cluster has no LoadBalancer)"
if [ "${NO_LOADBALANCER:-true}" = "true" ]; then
  for g in maas-default-gateway openshift-ai-inference; do
    oc -n openshift-ingress annotate gateways.gateway.networking.k8s.io "$g" \
      networking.istio.io/service-type=ClusterIP --overwrite || true
  done
fi

echo "4/5 Authorino listener TLS on (apply authorino-tls.yaml first)"
oc -n kuadrant-system patch authorino authorino --type merge \
  -p '{"spec":{"listener":{"tls":{"enabled":true}}}}'

echo "5/5 Kuadrant operator headroom (it also serves the gateway's policy plugin)"
# At the default 200m CPU it stalls when MaaS plans or models change, loses its
# leader lease and restarts; gateway pods started meanwhile answer 503 (K-1).
oc -n kuadrant-system patch subscription rhcl-operator --type merge -p \
  '{"spec":{"config":{"resources":{"requests":{"cpu":"200m","memory":"300Mi"},"limits":{"cpu":"2","memory":"1Gi"}}}}}'
echo "done. Next: ./verify.sh"
