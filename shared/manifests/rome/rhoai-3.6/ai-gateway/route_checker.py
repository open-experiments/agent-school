"""Route checker for the Praxis AI gateway (Agent School, RHOAI 3.6).

Praxis calls POST /route for every inference request, forwarding the caller's
Authorization header and a reshaped body (model, messages, tools, max_tokens).
The answer is {"route": "cpu" | "maas" | "deny", "reason": "..."}:

  deny  the key is not a valid MaaS key (checked against MaaS, cached 60 s)
  cpu   a simple request: short history, short prompt, and a short answer
        (a tool turn answers with a tool call, so it counts as short; a plain
        chat turn must ask for at most MAX_ANSWER_TOKENS)
  maas  everything else: MaaS serves the model the agent named

In an agent loop the first turns are short, so they run on CPU; once tool
results pile up the same loop moves to MaaS. Each request is judged alone.

Standard library only, so it runs on the plain UBI Python image.
"""
import hashlib, json, os, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAAS = os.environ.get("MAAS_URL", "http://maas-default-gateway-openshift-default.openshift-ingress.svc.cluster.local")
MAX_PROMPT_CHARS = int(os.environ.get("MAX_PROMPT_CHARS", "2000"))   # about 500 tokens
MAX_MESSAGES = int(os.environ.get("MAX_MESSAGES", "4"))
MAX_ANSWER_TOKENS = int(os.environ.get("MAX_ANSWER_TOKENS", "512"))
MAX_TOOLS = int(os.environ.get("MAX_TOOLS", "8"))
_keys = {}  # sha256(key) -> expiry


def key_ok(auth):
    if not auth.lower().startswith("bearer "):
        return False
    h = hashlib.sha256(auth.encode()).hexdigest()
    if _keys.get(h, 0) > time.time():
        return True
    req = urllib.request.Request(MAAS + "/v1/models", headers={"Authorization": auth})
    try:
        ok = urllib.request.urlopen(req, timeout=5).status == 200
    except Exception:
        ok = False
    if ok:
        _keys[h] = time.time() + 60
    return ok


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # [{"type": "text", "text": ...}, ...]
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def decide(auth, body):
    if not key_ok(auth):
        return "deny", "no valid MaaS key"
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
