#!/usr/bin/env bash
# Scan the files git would commit for credentials and personal data.
# Usage: shared/scan-secrets.sh            (tracked + staged + untracked, not ignored)
# Exit 1 on any finding. Run it before every commit; see SECURITY.md.
set -u
cd "$(git rev-parse --show-toplevel)" || exit 2

PATTERNS='-----BEGIN [A-Z ]*PRIVATE KEY-----|-----BEGIN CERTIFICATE-----'
PATTERNS+='|sk-oai-[A-Za-z0-9_-]{8,}|sk-ant-[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9]{32,}'
PATTERNS+='|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}'
PATTERNS+='|xox[baprs]-[A-Za-z0-9-]{10,}|hf_[A-Za-z0-9]{30,}|sha256~[A-Za-z0-9_-]{20,}'
PATTERNS+='|eyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.'
PATTERNS+='|client-(certificate|key)-data:'
PATTERNS+='|Co-Authored-By: Claude|claude\.ai/code/session'
# personal e-mail addresses (example.com and noreply are fine)
EMAIL='[A-Za-z0-9._%+-]+@(gmail|yahoo|hotmail|outlook|icloud|proton(mail)?|purdue|redhat|ibm)\.[a-z.]{2,}'

fail=0
files=$(git ls-files -co --exclude-standard)
# paths that must never be committed
bad=$(printf '%s\n' "$files" | grep -E '(^|/)(\.claude/|CLAUDE\.md$)|kubeconfig|kubeadmin-password|maas-apikey|student-credentials|\.(pem|key|p12|pfx|jks)$|(^|/)\.env$')
[ -n "$bad" ] && { echo "FORBIDDEN PATH:"; echo "$bad"; fail=1; }

hits=$(printf '%s\n' "$files" | grep -v -E '^shared/scan-secrets\.sh$|^shared/tapes/capture/capture\.js$|^docs/portal/build_rome36\.py$' \
  | tr '\n' '\0' | xargs -0 grep -n -I -E -e "$PATTERNS|$EMAIL" 2>/dev/null)
[ -n "$hits" ] && { echo "POSSIBLE SECRET OR PERSONAL DATA:"; echo "$hits" | cut -c1-200; fail=1; }

# compressed captures (tapes): credentials, personal e-mail, and ConfigMap values under
# credential-like keys that capture.js should have redacted. Public CA certs are expected.
gz=$(printf '%s\n' "$files" | grep -E '\.gz$')
if [ -n "$gz" ]; then
  zh=$(printf '%s\n' $gz | python3 -c '
import gzip, json, re, sys
SEC = re.compile(r"(key|token|secret|password|passwd|credential|auth)", re.I)
BAD = re.compile(sys.argv[1] + "|" + sys.argv[2])
for f in sys.stdin.read().split():
    t = gzip.open(f).read().decode("utf-8", "ignore")
    hits = sorted({m.group(0)[:60] for m in BAD.finditer(t) if "CERTIFICATE" not in m.group(0)})
    def walk(o):
        if isinstance(o, dict):
            if o.get("kind") == "ConfigMap" or ("data" in o and "metadata" in o and isinstance(o.get("data"), dict)):
                for k, v in (o.get("data") or {}).items():
                    if SEC.search(k) and isinstance(v, str) and v and "REDACTED" not in v:
                        hits.append("configmap %s key %s" % (o["metadata"].get("name"), k))
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    try: walk(json.loads(t))
    except ValueError: pass
    for h in hits[:5]: print(f + ": " + h)
' "$PATTERNS" "$EMAIL")
  [ -n "$zh" ] && { echo "POSSIBLE SECRET OR PERSONAL DATA in captures:"; echo "$zh"; fail=1; }
fi

[ $fail = 0 ] && echo "scan-secrets: clean ($(printf '%s\n' "$files" | wc -l | tr -d ' ') files)"
exit $fail
