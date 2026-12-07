#!/usr/bin/env bash
# Agent School regression suite: serves docs/ locally, runs the Playwright suites,
# then checks every course tape regenerates byte-identical from the Rome (RHOAI 3.6) captures.
# Prereqs: node + `npm i playwright` (+ `npx playwright install chromium`, or set CHROMIUM_PATH).
set -euo pipefail
cd "$(dirname "$0")/../.."   # repo root

echo "=== secret and personal-data scan"
shared/scan-secrets.sh

PORT="${PORT:-8777}"
export BASE_URL="http://localhost:${PORT}"
python3 -m http.server "$PORT" --directory docs &>/dev/null &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
sleep 1

for t in site portal-core extended; do
  echo "=== docs/tests/${t}.test.js"
  node "docs/tests/${t}.test.js"
done

echo "=== duration sync (site / tests / READMEs vs mp4s)"
if command -v ffprobe >/dev/null 2>&1; then
  python3 video/sync-durations.py --check
else
  echo "SKIP | ffprobe not installed — duration drift not checked"
fi

echo "=== tape regeneration stability"
# Each tape = the base capture + its course capture + the 3.6 platform refresh
# (telco-aix and models-as-a-service taken from the 301 capture). ":mlflow" takes
# only a capture's MLflow export.
T=shared/tapes
BASE="$T/rome36-tape-raw.json.gz"
PLAT="$T/rome36-tape-301.json.gz:telco-aix+models-as-a-service"
TMP=$(mktemp -d)
for c in 101 102 201 202 301 302; do
  case $c in
    301) src="$BASE,$T/rome36-tape-301.json.gz" ;;
    302) src="$BASE,$T/rome36-tape-302.json.gz,$T/rome36-tape-101.json.gz:mlflow,$PLAT" ;;  # eval re-run after the judge fix
    *)   src="$BASE,$T/rome36-tape-$c.json.gz,$PLAT" ;;
  esac
  d=$(ls -d ${c}-*/)
  python3 docs/portal/build_rome36.py "$c" "$src" "${d}MANUAL.md" "$TMP/${c}.json" >/dev/null
  cmp -s "$TMP/${c}.json" "docs/portal/tapes/${c}-rome.json" && echo "PASS | $c tape regen byte-identical" || { echo "FAIL | $c tape drifts from generator"; exit 1; }
done
echo
echo "ALL SUITES GREEN"
