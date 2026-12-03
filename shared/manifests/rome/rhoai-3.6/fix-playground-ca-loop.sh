#!/bin/bash
# Workaround for lessons-learned G-1 (RHOAI 3.6.0-ea.2): the Playground server
# restarts every few seconds because the OGX operator rebuilds its CA bundle
# in random order. Run AFTER "Add to playground" in the project, when you see
# many lsd-genai-playground-* pods. Usage: ./fix-playground-ca-loop.sh <project>
set -euo pipefail
N=${1:?usage: $0 <project-namespace>}
T=$(mktemp)
{ oc -n "$N" get cm odh-trusted-ca-bundle -o jsonpath='{.data.ca-bundle\.crt}'; echo
  oc -n "$N" get cm odh-trusted-ca-bundle -o jsonpath='{.data.odh-ca-bundle\.crt}'; echo
  oc -n "$N" get cm ogx-router-ca-bundle  -o jsonpath='{.data.ca-bundle\.crt}'; echo; } > "$T"
oc -n "$N" create configmap genai-playground-trust --from-file=ca-bundle.crt="$T" \
  --dry-run=client -o yaml | oc apply -f -
oc -n "$N" label configmap genai-playground-trust ogx.io/watch=true --overwrite
oc -n "$N" patch ogxserver lsd-genai-playground --type json -p \
  '[{"op":"replace","path":"/spec/tls/trust/caCertificates","value":[{"key":"ca-bundle.crt","name":"genai-playground-trust"}]}]'
oc -n "$N" label configmap odh-trusted-ca-bundle ogx.io/watch- || true
rm -f "$T"
echo "waiting for the Playground server to settle..."
oc -n "$N" rollout status deployment/lsd-genai-playground --timeout=180s
G1=$(oc -n "$N" get deployment lsd-genai-playground -o jsonpath='{.metadata.generation}'); sleep 45
G2=$(oc -n "$N" get deployment lsd-genai-playground -o jsonpath='{.metadata.generation}')
[ "$G1" = "$G2" ] && echo "OK: stable (generation $G2)" || echo "STILL CHANGING ($G1 -> $G2): re-run, the dashboard may have re-added the label"
