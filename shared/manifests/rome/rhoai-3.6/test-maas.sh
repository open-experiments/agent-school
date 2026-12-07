#!/bin/bash
# Smoke-test the MaaS endpoint. Usage:  MAAS_API_KEY=sk-... ./test-maas.sh
# (never commit the key; create it in Gen AI studio -> API keys)
set -u
: "${MAAS_API_KEY:?set MAAS_API_KEY}"
H=${MAAS_HOST:-https://maas.apps.rome.narlabs.io}
M=${MAAS_MODEL:-redhataiqwen36-35b-a3b-fp8}
NS=${MAAS_MODEL_NS:-telco-aix}
# TLS is verified. For a self-signed router cert, export the cluster's ingress CA:
#   oc -n openshift-config-managed get cm default-ingress-cert -o jsonpath='{.data.ca-bundle\.crt}' > router-ca.pem
#   MAAS_CA=router-ca.pem ./test-maas.sh
CA=(); [ -n "${MAAS_CA:-}" ] && CA=(--cacert "$MAAS_CA")
BODY='{"model":"'"$M"'","max_tokens":200,"messages":[{"role":"user","content":"Reply with the single word: pong"}]}'
echo "== GET /v1/models"
curl -s "${CA[@]}" -m 20 -w '\nHTTP %{http_code}\n' "$H/v1/models" -H "Authorization: Bearer $MAAS_API_KEY" | tail -c 600
echo "== POST /$NS/$M/v1/chat/completions"
curl -s "${CA[@]}" -m 90 -w '\nHTTP %{http_code}\n' "$H/$NS/$M/v1/chat/completions" \
  -H "Authorization: Bearer $MAAS_API_KEY" -H 'Content-Type: application/json' -d "$BODY" | tail -c 600
