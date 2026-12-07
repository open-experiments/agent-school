"""NOC Assistant: a single-agent tool-calling loop.

Runs against any OpenAI-compatible endpoint (vLLM on RHOAI, MaaS, Llama
Stack's compatible API). The harness is deliberately small so the loop is
readable: plan -> tool call -> observe -> repeat -> answer.

Offline mode (--offline) replays a scripted episode with no endpoint, so the
loop mechanics and traces can be studied before any model is involved.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.lib import TOOL_HANDLERS, TOOL_SCHEMAS  # noqa: E402

SYSTEM_PROMPT = (
    "You are a NOC assistant for a 5G core (AMF, SMF, UPF). "
    "Use tools to inspect telemetry and runbooks before answering. "
    "Ground every claim in tool output; never invent KPI values. "
    "Finish with: findings, probable cause, and recommended next action."
)

MAX_TURNS = 6


COURSE = "101"


def trace(step: str, detail: str) -> None:
    print(f"[trace] {time.strftime('%H:%M:%S')} {step:<12} {detail}")


# ---------------------------------------------------------------- tracing
# One agent run = one MLflow trace: an AGENT root span, with the model calls
# (mlflow.openai.autolog) and every tool call (TOOL span) nested inside it.
# Runs that share AGENT_SESSION_ID are grouped under Sessions in the UI.
_MLFLOW = None  # set by _enable_mlflow(); None means tracing is off
SESSION_ID = os.environ.get("AGENT_SESSION_ID") or f"{COURSE}-{uuid.uuid4().hex[:8]}"


@contextlib.contextmanager
def span(name: str, span_type: str, inputs=None):
    """An MLflow span when tracing is on, otherwise nothing."""
    if _MLFLOW is None:
        yield None
        return
    with _MLFLOW.start_span(name=name, span_type=span_type) as s:
        if inputs is not None:
            s.set_inputs(inputs)
        yield s


def tag_trace(**tags) -> None:
    """Tags you can filter traces by, plus the session the run belongs to."""
    if _MLFLOW is None:
        return
    try:
        _MLFLOW.update_current_trace(
            tags={"course": COURSE, **{k: str(v) for k, v in tags.items()}},
            metadata={"mlflow.trace.session": SESSION_ID,
                      "mlflow.trace.user": os.environ.get("AGENT_USER", "agent-school")})
    except Exception as exc:  # tracing must never break the loop
        trace("mlflow", f"trace tags skipped ({exc})")


def run_tool(name: str, args: dict) -> str:
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        return json.dumps({"error": f"unknown tool {name}"})
    trace("tool-call", f"{name}({json.dumps(args)})")
    with span(name, "TOOL", args) as s:
        result = handler(**args)
        if s is not None:
            s.set_outputs(result)
    trace("tool-result", result[:160] + ("..." if len(result) > 160 else ""))
    return result


def _make_client():
    """OpenAI client; with LLM_WIRE_LOG set, every HTTP request/response to
    the model endpoint is appended to that file as JSONL (auth redacted).
    Used by the QA evidence packs under QA/."""
    from openai import OpenAI  # imported lazily so offline mode needs no SDK

    base = dict(
        base_url=os.environ["LLM_BASE_URL"],
        api_key=os.environ.get("LLM_API_KEY", "none"),
    )
    wire_path = os.environ.get("LLM_WIRE_LOG")
    # Optional: trust a private CA (e.g. self-signed OpenShift router cert)
    # without touching the system trust store. Point LLM_CA_BUNDLE at a PEM
    # file holding the endpoint's cert chain.
    ca_bundle = os.environ.get("LLM_CA_BUNDLE")
    if not wire_path and not ca_bundle:
        return OpenAI(**base)

    try:  # openai 3.x ships httpx2 (same API); openai 1.x/2.x ship httpx
        import httpx2 as httpx
    except ImportError:
        import httpx

    verify = ca_bundle if ca_bundle else True
    if not wire_path:
        return OpenAI(http_client=httpx.Client(verify=verify), **base)

    def _append(record: dict) -> None:
        with open(wire_path, "a", encoding="utf-8") as wire:
            wire.write(json.dumps(record) + "\n")

    def _redact(headers):
        return {
            k: ("***REDACTED***" if k.lower() == "authorization" else v)
            for k, v in headers.items()
        }

    def on_request(request: "httpx.Request") -> None:
        try:
            body = json.loads(request.content) if request.content else None
        except Exception:
            body = "<non-json>"
        _append({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "direction": "request", "method": request.method,
            "url": str(request.url), "headers": _redact(request.headers),
            "body": body,
        })

    def on_response(response: "httpx.Response") -> None:
        response.read()
        try:
            body = json.loads(response.content)
        except Exception:
            body = "<non-json>"
        _append({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "direction": "response", "status": response.status_code,
            "body": body,
        })

    http_client = httpx.Client(
        verify=verify, event_hooks={"request": [on_request], "response": [on_response]}
    )
    return OpenAI(http_client=http_client, **base)


def _tool_args(raw):
    """Tool arguments as a dict. Some small models send the JSON object
    encoded twice (a JSON string that holds JSON); decode until it is one."""
    args = json.loads(raw or "{}")
    if isinstance(args, str):
        args = json.loads(args)
    return args if isinstance(args, dict) else {}


def run_live(question: str) -> str:
    client = _make_client()
    model = os.environ["LLM_MODEL"]

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    for turn in range(MAX_TURNS):
        # The last turn offers no tools: the model must answer from the
        # evidence it has gathered instead of the loop giving up silently.
        last = turn == MAX_TURNS - 1
        resp = client.chat.completions.create(
            model=model, messages=messages, temperature=0.2,
            **({} if last else {"tools": TOOL_SCHEMAS}),
        )
        msg = resp.choices[0].message
        if not msg.tool_calls:
            trace("answer", f"turn {turn + 1}" + (" (tool budget spent)" if last else ""))
            return msg.content or ""
        turn_msg = msg.model_dump(exclude_none=True)
        # Keep each call's arguments as we decoded them: behind the AI
        # gateway the next turn may run on another model, and some chat
        # templates reject a small model's double-encoded arguments.
        for saved in turn_msg["tool_calls"]:
            saved["function"]["arguments"] = json.dumps(
                _tool_args(saved["function"]["arguments"]))
        messages.append(turn_msg)
        for saved in turn_msg["tool_calls"]:
            result = run_tool(saved["function"]["name"],
                              json.loads(saved["function"]["arguments"]))
            messages.append(
                {"role": "tool", "tool_call_id": saved["id"], "content": result}
            )
    return "Stopped: reached max tool turns without a final answer."


def run_offline(question: str) -> str:
    """Scripted episode: same loop shape, deterministic plan, no model.

    Mirrors the source experiment's pipeline on the real dataset: alert feed
    first, Isolation Forest anomalies second, runbook lookup third.
    """
    trace("plan", f"offline episode for: {question!r}")
    alerts = json.loads(run_tool("get_active_alerts", {"component": "all"}))["alerts"]
    if not alerts:
        return "Alert feed is empty; nothing to investigate."
    critical = [a for a in alerts if a["severity"] == "CRITICAL"] or alerts
    lead = critical[0]
    component = lead["component"].lower()

    anomalies = json.loads(run_tool("detect_anomalies", {"nf": component}))["anomalies"]
    run_tool("get_kpi_summary", {"nf": component, "window_minutes": 60})  # traced; the answer points to it
    guidance = json.loads(run_tool("search_runbooks", {"query": lead["type"].replace("_", " ").lower()}))
    runbook = guidance["results"][0]["runbook"] if guidance["results"] else "none found"

    deltas = ", ".join(f"{k} {v:+.1f}%" for k, v in list(lead["kpi_delta_percent"].items())[:4]) or "see alert feed"
    return (
        f"Findings: {len(alerts)} alerts in feed; lead incident {lead['type']} "
        f"({lead['severity']}) on {lead['component']} from {lead['start_time']} "
        f"to {lead['end_time']}; KPI movement: {deltas}. Isolation Forest "
        f"flags {len(anomalies)} anomalous readings on {lead['component']}.\n"
        f"Probable cause: {lead['description']}.\n"
        f"Recommended next action: follow {runbook}; validate KPIs against the "
        f"last-hour summary after remediation."
    )


def _enable_mlflow() -> None:
    """Optional: mirror agent traces to MLflow (RHOAI 3.x Experiments tab).

    Plain MLflow needs only MLFLOW_TRACKING_URI. RHOAI's managed MLflow is
    workspace-scoped and RBAC-fronted: every request must carry an
    X-MLFLOW-WORKSPACE header (the data science project name) and a Bearer
    token authorized on that namespace. Set MLFLOW_WORKSPACE to enable the
    header shim; the token comes from MLFLOW_TRACKING_TOKEN or, in-cluster,
    from the pod's ServiceAccount. Tracing must never break the agent loop.
    """
    uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not uri:
        return
    workspace = os.environ.get("MLFLOW_WORKSPACE")
    try:
        if workspace:
            if not os.environ.get("MLFLOW_TRACKING_TOKEN"):
                sa_token = Path("/var/run/secrets/kubernetes.io/serviceaccount/token")
                if sa_token.exists():
                    os.environ["MLFLOW_TRACKING_TOKEN"] = sa_token.read_text().strip()
            # RHOAI's MLflow serves the cluster-internal service cert
            os.environ.setdefault("MLFLOW_TRACKING_INSECURE_TLS", "true")

            from mlflow.utils import rest_utils

            _orig_http_request = rest_utils.http_request

            def _with_workspace(host_creds, endpoint, method, *a, **kw):
                headers = dict(kw.pop("extra_headers", None) or {})
                headers["X-MLFLOW-WORKSPACE"] = workspace
                # RHOAI serves the MLflow API under /mlflow but the OTLP
                # span-ingest route at the server root. Rewriting the host for
                # /v1/traces keeps span data in the tracking store (required
                # by server-side LLM judges), instead of the artifact-store
                # fallback the 404 would otherwise trigger.
                if endpoint == "/v1/traces" and host_creds.host.rstrip("/").endswith("/mlflow"):
                    import copy

                    host_creds = copy.copy(host_creds)
                    host_creds.host = host_creds.host.rstrip("/")[: -len("/mlflow")]
                return _orig_http_request(host_creds, endpoint, method, *a,
                                          extra_headers=headers, **kw)

            rest_utils.http_request = _with_workspace
            # rest_store binds http_request by name at import time, so patch
            # its reference too (it carries the /v1/traces span upload).
            from mlflow.store.tracking import rest_store as _rest_store

            _rest_store.http_request = _with_workspace

        import mlflow

        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(os.environ.get("MLFLOW_EXPERIMENT", "101-noc-assistant"))
        mlflow.openai.autolog()
        global _MLFLOW
        _MLFLOW = mlflow
        suffix = f" (workspace {workspace})" if workspace else ""
        trace("mlflow", f"autolog enabled -> {uri}{suffix}")
    except Exception as exc:  # tracing must never break the loop
        trace("mlflow", f"disabled ({exc})")


def main() -> None:
    parser = argparse.ArgumentParser(description="NOC Assistant agent")
    parser.add_argument("question", nargs="?", default="Why is UPF throughput degraded?")
    parser.add_argument("--offline", action="store_true", help="run scripted episode without an LLM endpoint")
    args = parser.parse_args()

    _enable_mlflow()

    with span("noc_agent", "AGENT", {"question": args.question}) as root:
        tag_trace(model=os.environ.get("LLM_MODEL", "offline"),
                  mode="offline" if args.offline else "live")
        answer = run_offline(args.question) if args.offline else run_live(args.question)
        if root is not None:
            root.set_outputs(answer)
    print("\n=== NOC Assistant ===")
    print(answer)


if __name__ == "__main__":
    main()
