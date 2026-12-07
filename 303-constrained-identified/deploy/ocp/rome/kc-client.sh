#!/bin/sh
# Add (or update) a Keycloak client in realm "agents" that authenticates with a
# SPIFFE JWT-SVID. Runs inside the Keycloak pod; the admin credential is the
# operator's bootstrap admin, read from the pod's own environment.
#   oc -n keycloak-303 exec -i keycloak-303-0 -- sh -s CLIENT_ID SPIFFE_ID < kc-client.sh
set -e
CID="$1"; SUB="$2"
KC=/opt/keycloak/bin/kcadm.sh
$KC config credentials --config /tmp/kcadm.config --server http://localhost:8080 --realm master \
  --user "$KC_BOOTSTRAP_ADMIN_USERNAME" --password "$KC_BOOTSTRAP_ADMIN_PASSWORD" >/dev/null
ID=$($KC get clients --config /tmp/kcadm.config -r agents -q clientId="$CID" --fields id --format csv --noquotes)
if [ -z "$ID" ]; then
  $KC create clients --config /tmp/kcadm.config -r agents -s clientId="$CID" -s enabled=true \
    -s publicClient=false -s standardFlowEnabled=false -s serviceAccountsEnabled=true \
    -s clientAuthenticatorType=federated-jwt \
    -s 'attributes={"jwt.credential.issuer":"spiffe","jwt.credential.sub":"'"$SUB"'"}'
  echo "created client $CID -> $SUB"
else
  $KC update clients/$ID --config /tmp/kcadm.config -r agents \
    -s 'attributes={"jwt.credential.issuer":"spiffe","jwt.credential.sub":"'"$SUB"'"}'
  echo "updated client $CID -> $SUB"
fi
rm -f /tmp/kcadm.config
