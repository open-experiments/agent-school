#!/bin/sh
# Enable or disable one Keycloak client in realm "agents" (revocation lab).
#   oc -n keycloak-303 exec -i keycloak-303-0 -- sh -s sandbox-a false < kc-client-enabled.sh
set -e
CID="$1"; ON="$2"
KC=/opt/keycloak/bin/kcadm.sh
$KC config credentials --config /tmp/kcadm.config --server http://localhost:8080 --realm master \
  --user "$KC_BOOTSTRAP_ADMIN_USERNAME" --password "$KC_BOOTSTRAP_ADMIN_PASSWORD" >/dev/null
ID=$($KC get clients --config /tmp/kcadm.config -r agents -q clientId="$CID" --fields id --format csv --noquotes)
$KC update clients/$ID --config /tmp/kcadm.config -r agents -s enabled=$ON
echo "$(date -u +%FT%TZ) client $CID enabled=$ON"
rm -f /tmp/kcadm.config
