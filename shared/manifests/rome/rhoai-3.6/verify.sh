#!/bin/bash
# Checks that a cluster is ready for the Agent School RHOAI 3.6 path.
# Read-only except for one short chat request to the model. Usage:
#   ./verify.sh                      # platform + model
#   COURSE_NS=agent-school ./verify.sh   # also the course 101 pieces
MODEL_NS=${MODEL_NS:-telco-aix}
MODEL=${MODEL:-redhataiqwen36-35b-a3b-fp8}
COURSE_NS=${COURSE_NS:-}
APPS_NS=${APPS_NS:-redhat-ods-applications}
pass=0; fail=0
ok()  { echo "  PASS  $1"; pass=$((pass+1)); }
bad() { echo "  FAIL  $1"; [ -n "${2:-}" ] && echo "        fix: $2"; fail=$((fail+1)); }
jp()  { oc "${@:1:$#-1}" -o jsonpath="${!#}" 2>/dev/null; }
cond(){ # kind name ns type -> status
  oc -n "$3" get "$1" "$2" -o jsonpath="{.status.conditions[?(@.type==\"$4\")].status}" 2>/dev/null; }

echo "Platform"
v=$(oc get csv -n redhat-ods-operator -o name 2>/dev/null | grep rhods-operator | sed 's/.*rhods-operator\.//')
case "$v" in *3.6*) ok "RHOAI operator $v";; *) bad "RHOAI operator is '$v', expected 3.6.x" "install rhods-operator from the beta channel";; esac
[ "$(jp get datasciencecluster default-dsc '{.status.conditions[?(@.type=="Ready")].status}')" = True ] \
  && ok "DataScienceCluster Ready" || bad "DataScienceCluster not Ready" "oc get datasciencecluster default-dsc -o yaml"
for c in aigateway.modelsAsAService mcplifecycleoperator ogx; do
  s=$(jp get datasciencecluster default-dsc "{.spec.components.$c.managementState}")
  [ "$s" = Managed ] && ok "DSC $c Managed" || bad "DSC $c is '$s'" "./platform-patches.sh"
done
for f in genAiStudio guardrails mcpCatalog modelAsService promptManagement toolCalling; do
  s=$(jp -n "$APPS_NS" get odhdashboardconfig odh-dashboard-config "{.spec.dashboardConfig.$f}")
  [ "$s" = true ] && ok "dashboard flag $f" || bad "dashboard flag $f is '$s'" "./platform-patches.sh"
done

echo "Gateways and auth"
for g in openshift-ai-inference maas-default-gateway; do
  [ "$(cond gateways.gateway.networking.k8s.io "$g" openshift-ingress Programmed)" = True ] && ok "Gateway $g Programmed" \
    || bad "Gateway $g not Programmed" "gateways.yaml / maas-gateway.yaml; without a LoadBalancer annotate service-type=ClusterIP"
done
[ "$(jp -n kuadrant-system get authorino authorino '{.spec.listener.tls.enabled}')" = true ] \
  && ok "Authorino listener TLS on" || bad "Authorino listener TLS off" "authorino-tls.yaml then ./platform-patches.sh"
oc -n openshift-ingress get envoyfilter openshift-ai-inference-authn-ssl >/dev/null 2>&1 \
  && ok "TLS-to-Authorino filter on inference gateway" || bad "missing EnvoyFilter openshift-ai-inference-authn-ssl" "oc apply -f authorino-tls.yaml"
oc -n openshift-ingress get networkpolicy payload-processing-allow-inference-gateways >/dev/null 2>&1 \
  && ok "payload-processing admits inference gateways" || bad "missing NetworkPolicy" "oc apply -f networkpolicies.yaml"

lim=$(oc -n kuadrant-system get deploy kuadrant-operator-controller-manager -o jsonpath='{.spec.template.spec.containers[0].resources.limits.cpu}' 2>/dev/null)
case "$lim" in 200m|"") bad "Kuadrant operator CPU limit is ${lim:-unset}: it stalls on MaaS changes and gateways go 503" "./platform-patches.sh (step 5)";; *) ok "Kuadrant operator CPU limit $lim";; esac
[ "$(oc -n kuadrant-system get endpoints kuadrant-operator-wasm -o jsonpath='{.subsets[0].addresses[0].ip}' 2>/dev/null)" ] \
  && ok "gateway policy plugin is being served" || bad "gateway policy plugin not served (operator not Ready)" "wait for the operator, then: oc -n openshift-ingress rollout restart deploy/maas-default-gateway-openshift-default"

echo "Model ($MODEL_NS/$MODEL)"
[ "$(cond llminferenceservice "$MODEL" "$MODEL_NS" Ready)" = True ] && ok "LLMInferenceService Ready" \
  || bad "LLMInferenceService not Ready" "deploy from the model catalog, then oc apply -f vllm-qwen36.yaml"
free=$(oc get nodes -o jsonpath='{range .items[*]}{.status.allocatable.nvidia\.com/gpu}{"\n"}{end}' 2>/dev/null | awk '{s+=$1} END{print s+0}')
[ "$free" -ge 1 ] && ok "$free GPU(s) allocatable on the cluster" || bad "no nvidia.com/gpu allocatable" "install the NVIDIA GPU operator"
[ "$(jp -n "$MODEL_NS" get maasmodelref "$MODEL" '{.status.phase}')" = Ready ] && ok "MaaSModelRef Ready" \
  || bad "MaaSModelRef not Ready (only needed for MaaS)" "oc apply -f maas-qwen.yaml"
# Callers reach the model through MaaS with an API key (maas-keys.yaml).
KEY_NS="${KEY_NS:-agent-school}"
U=$(oc -n "$KEY_NS" get secret llm-credentials -o jsonpath='{.data.LLM_BASE_URL}' 2>/dev/null | base64 -d 2>/dev/null)
K=$(oc -n "$KEY_NS" get secret llm-credentials -o jsonpath='{.data.LLM_API_KEY}' 2>/dev/null | base64 -d 2>/dev/null)
BODY="{\"model\":\"$MODEL\",\"max_tokens\":20,\"messages\":[{\"role\":\"user\",\"content\":\"Reply with the single word: pong\"}]}"
if [ -z "$K" ] || [ "$K" = none ]; then
  bad "no MaaS key in $KEY_NS/llm-credentials" "oc apply -f maas-keys.yaml"; out=""
else
  ok "MaaS key present in $KEY_NS/llm-credentials"
  out=$(oc -n "$KEY_NS" run verify-chat-$$ --rm -i --restart=Never --quiet \
    --image=registry.access.redhat.com/ubi9/ubi-minimal:latest \
    --env="U=$U" --env="K=$K" --env="B=$BODY" -- sh -c \
    'echo "nokey=$(curl -s -o /dev/null -w %{http_code} -m 30 $U/models)"; curl -s -m 60 $U/chat/completions -H "Authorization: Bearer $K" -H "Content-Type: application/json" -d "$B"' 2>/dev/null)
  case "$out" in *nokey=401*) ok "model refuses callers without a key (401)";;
    *) bad "model answers without a key" "set security.opendatahub.io/enable-auth: \"true\" (vllm-qwen36.yaml)";; esac
  case "$out" in *'"content":"'*pong*) ok "chat completion through MaaS answered";;
    *) bad "chat completion through MaaS failed: ${out:0:120}" "check the gateway pod log in openshift-ingress";; esac
fi
case "$out" in *'"reasoning":"'?*) bad "model returned reasoning text: thinking is on by default" "add --default-chat-template-kwargs to VLLM_ADDITIONAL_ARGS (vllm-qwen36.yaml); guardrails need it";; *) ok "thinking off by default (guardrails need this)";; esac

if [ -n "$COURSE_NS" ]; then
  echo "Course 101 in $COURSE_NS"
  u=$(oc -n "$COURSE_NS" get secret llm-credentials -o jsonpath='{.data.LLM_BASE_URL}' 2>/dev/null | base64 -d 2>/dev/null)
  case "$u" in *"$MODEL"*) ok "llm-credentials points at $MODEL";; *) bad "llm-credentials points at '${u:-nothing}'" "oc apply -f shared/manifests/rome/rhoai-3.6/maas-keys.yaml";; esac
  oc -n "$COURSE_NS" get istag noc-assistant:latest >/dev/null 2>&1 && ok "image noc-assistant:latest built" \
    || bad "image noc-assistant:latest missing" "oc -n $COURSE_NS start-build noc-assistant --follow"
  for d in noc-telemetry noc-runbooks; do
    [ "$(jp -n "$COURSE_NS" get mcpserver "$d" '{.status.conditions[?(@.type=="Ready")].status}')" = True ] && ok "MCP server $d ready (platform-managed)" \
      || bad "MCP server $d not ready" "oc apply -f 101-noc-assistant/deploy/ocp/rome/genai-studio/mcp-platform.yaml"
  done
  [ "$(jp -n mcp-system get mcpgatewayextension mcp-gateway-extension '{.status.conditions[?(@.type=="Ready")].status}')" = True ] && ok "MCP gateway ready" \
    || bad "MCP gateway not ready" "oc apply -f shared/manifests/rome/rhoai-3.6/mcp-gateway.yaml (twice, see its header)"
  for d in noc-telemetry noc-runbooks; do
    [ "$(jp -n "$COURSE_NS" get mcpserverregistration "$d" '{.status.conditions[?(@.type=="Ready")].status}')" = True ] && ok "MCP server $d behind the gateway" \
      || bad "MCP server $d not on the gateway" "oc apply -f 101-noc-assistant/deploy/ocp/rome/genai-studio/mcp-gateway.yaml"
  done
  oc -n "$APPS_NS" get configmap gen-ai-aa-mcp-servers >/dev/null 2>&1 && ok "MCP servers registered for Gen AI studio" \
    || bad "MCP registration missing" "oc apply -f 101-noc-assistant/deploy/ocp/rome/genai-studio/mcp-registration.yaml"
  if oc -n "$COURSE_NS" get deployment lsd-genai-playground >/dev/null 2>&1; then
    g1=$(jp -n "$COURSE_NS" get deployment lsd-genai-playground '{.metadata.generation}'); sleep 30
    g2=$(jp -n "$COURSE_NS" get deployment lsd-genai-playground '{.metadata.generation}')
    [ "$g1" = "$g2" ] && ok "Playground server stable" || bad "Playground server keeps restarting ($g1 -> $g2)" "./fix-playground-ca-loop.sh $COURSE_NS"
  else echo "  SKIP  Playground not created yet (Gen AI studio -> AI asset endpoints -> Add to playground)"; fi
fi
echo; echo "$pass passed, $fail failed"; [ "$fail" -eq 0 ]
