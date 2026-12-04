"""Route checker for the Praxis AI gateway (Agent School, RHOAI 3.6).

Praxis calls POST /route for every inference request, forwarding the caller's
Authorization header and a reshaped body (model, messages, tools, max_tokens).
The answer is {"route": "cpu" | "maas" | "deny", "reason": "..."}:

  deny  MaaS rejected the key (401/403 on /v1/models; a good key is cached 60 s)
  cpu   a simple request: short history, short prompt, and a short answer
        (a tool turn answers with a tool call, so it counts as short; a plain
        chat turn must ask for at most MAX_ANSWER_TOKENS)
  maas  everything else: MaaS serves the model the agent named

In an agent loop the first turns are short, so they run on CPU; once tool
results pile up the same loop moves to MaaS. Each request is judged alone.

Standard library only, so it runs on the plain UBI Python image.
"""
import hashlib, json, os, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAAS = os.environ.get("MAAS_URL", "http://maas-default-gateway-openshift-default.openshift-ingress.svc.cluster.local")
MAX_PROMPT_CHARS = int(os.environ.get("MAX_PROMPT_CHARS", "2000"))   # about 500 tokens
MAX_MESSAGES = int(os.environ.get("MAX_MESSAGES", "4"))
MAX_ANSWER_TOKENS = int(os.environ.get("MAX_ANSWER_TOKENS", "512"))
MAX_TOOLS = int(os.environ.get("MAX_TOOLS", "8"))
_keys = {}  # sha256(key) -> expiry


def key_state(auth):
    """'ok', 'bad' (MaaS said no) or 'unknown' (MaaS could not be asked)."""
    if not auth.lower().startswith("bearer "):
        return "bad"
    h = hashlib.sha256(auth.encode()).hexdigest()
    if _keys.get(h, 0) > time.time():
        return "ok"
    req = urllib.request.Request(MAAS + "/v1/models", headers={"Authorization": auth})
    for attempt in (1, 2):  # one retry: MaaS's key lookup has the odd transient 5xx
        try:
            urllib.request.urlopen(req, timeout=15)
            _keys[h] = time.time() + 60
            return "ok"
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                return "bad"
            print(json.dumps({"key_check": f"HTTP {e.code}", "attempt": attempt}), flush=True)
        except Exception as e:
            print(json.dumps({"key_check": repr(e)[:200], "attempt": attempt}), flush=True)
        time.sleep(0.5)
    return "unknown"


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # [{"type": "text", "text": ...}, ...]
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def decide(auth, body):
    key = key_state(auth)
    if key == "bad":
        return "deny", "no valid MaaS key"
    if key == "unknown":  # MaaS checks the key itself; only the CPU path needs it confirmed
        return "maas", "key not checked (MaaS unreachable); MaaS will check it"
    msgs = body.get("messages") or []
    tools = body.get("tools") or []
    if len(tools) > MAX_TOOLS:
        return "maas", f"{len(tools)} tools > {MAX_TOOLS}"
    if len(msgs) > MAX_MESSAGES:
        return "maas", f"{len(msgs)} messages > {MAX_MESSAGES}"
    chars = sum(len(text_of(m.get("content"))) for m in msgs if isinstance(m, dict))
    if chars > MAX_PROMPT_CHARS:
        return "maas", f"prompt {chars} chars > {MAX_PROMPT_CHARS}"
    want = body.get("max_tokens") or body.get("max_completion_tokens")
    if want is not None and (not isinstance(want, int) or want > MAX_ANSWER_TOKENS):
        return "maas", f"max_tokens {want} > {MAX_ANSWER_TOKENS}"
    if want is None and not tools:
        return "maas", "chat turn with no max_tokens"
    kind = f"tool turn ({len(tools)} tools)" if tools else f"chat turn, max_tokens {want}"
    return "cpu", f"simple: {kind}, {len(msgs)} messages, {chars} chars"


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            body = {}
        route, reason = decide(self.headers.get("Authorization", ""), body if isinstance(body, dict) else {})
        out = json.dumps({"route": route, "reason": reason}).encode()
        print(json.dumps({"route": route, "reason": reason, "model": body.get("model") if isinstance(body, dict) else None}), flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):  # health
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
