#!/usr/bin/env bash
# Raw captures for 303, 304 and 401 (oc CLI, logged in to Rome). Their lab
# Jobs expire, so each capture also carries the course's committed QA logs.
# Run from the repo root; then build the tapes (see shared/tapes/README.md).
set -euo pipefail
C=shared/tapes/capture/capture-oc.py
qa() { for f in "$@"; do b=$(basename "$f"); b=${b%.*}; [ "$b" = README ] || printf -- '--qa-log %s=%s ' "$b" "$f"; done; }

# shellcheck disable=SC2046
python3 $C --cluster rome --ns openshell-303,tools-303,keycloak-303,zero-trust-workload-identity-manager \
  $(qa 303-constrained-identified/QA/*.log) -o shared/tapes/rome36-tape-303.json.gz
# shellcheck disable=SC2046
python3 $C --cluster rome --ns agent-school,openshell-303,openshell --no-pod-logs agent-school,openshell-303,openshell \
  $(qa 304-agent-secops/QA/*.log) -o shared/tapes/rome36-tape-304.json.gz
# shellcheck disable=SC2046
python3 $C --cluster rome --ns openshell \
  $(qa 401-skilled-governed/QA/*.log 401-skilled-governed/QA/answer-*.md) -o shared/tapes/rome36-tape-401.json.gz
