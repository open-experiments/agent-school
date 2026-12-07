"""RCA Investigator: a two-phase research agent with Tier-2 model routing.

Phase 1 (investigate): a small model drives the tool loop, pulling the
incident and retrieving evidence from the RAG backend.
Phase 2 (write): a large model gets the collected evidence and writes the
RCA report; every claim must cite retrieved record ids.

Tier-2 routing in miniature: cheap model where volume is, strong model where
judgment is. Set LLM_MODEL_SMALL / LLM_MODEL_LARGE (both fall back to
LLM_MODEL). The report is written to reports/ so the session stays ephemeral.

Offline mode (--offline) runs the same shape deterministically with no LLM.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.lib import TOOL_HANDLERS, TOOL_SCHEMAS  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent.parent
# Containers run with a random UID on OpenShift; point REPORT_DIR at a
# writable mount (emptyDir/PVC) there. Defaults to the repo dir locally.
REPORT_DIR = Path(os.environ.get("REPORT_DIR", BASE_DIR / "reports"))

INVESTIGATOR_PROMPT = (
    "You are an RCA investigator for a 5G core. Gather evidence: first call "
    "get_incident, then call retrieve_evidence with 2-4 focused queries "
    "(KPI names, alert types, time windows). When you have enough evidence, "
    "reply with a short bullet list of the key evidence found. Do not write "
    "the report."
)

WRITER_PROMPT = (
    "You are writing a root-cause analysis for a 5G core incident. Use ONLY "
    "the evidence records provided. Every factual claim must cite record ids "
    "in brackets, like [amf-281] or [alert-0]. Structure: Incident, Evidence, "
    "Root cause, Contributing factors, Recommended remediation. If evidence "
    "is insufficient for a claim, say so rather than inventing it."
)

# Investigation budget: max phase-1 tool turns. A real operational knob
# (cost and latency bound); the loop hands whatever evidence it gathered to
# phase 2 when the budget runs out.
MAX_TURNS = int(os.environ.get("RCA_MAX_TURNS", "6"))


COURSE = "201"


def trace(step: str, detail: str) -> None:
    print(f"[trace] {time.strftime('%H:%M:%S')} {step:<12} {detail}", flush=True)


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
    """OpenAI client; LLM_WIRE_LOG appends wire-level JSONL (auth redacted)."""
    from openai import OpenAI

    base = dict(base_url=os.environ["LLM_BASE_URL"],
                api_key=os.environ.get("LLM_API_KEY", "none"))
    wire_path = os.environ.get("LLM_WIRE_LOG")
    if not wire_path:
        return OpenAI(**base)

    try:  # openai 3.x ships httpx2 (same API); openai 1.x/2.x ship httpx
        import httpx2 as httpx
    except ImportError:
        import httpx

    def dump(direction: str, **fields) -> None:
        with open(wire_path, "a", encoding="utf-8") as wire:
            wire.write(json.dumps({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "direction": direction, **fields}) + "\n")

    def on_request(request: "httpx.Request") -> None:
        try:
            body = json.loads(request.content) if request.content else None
        except Exception:
            body = "<non-json>"
        headers = {k: ("***REDACTED***" if k.lower() == "authorization" else v)
                   for k, v in request.headers.items()}
        dump("request", method=request.method, url=str(request.url),
             headers=headers, body=body)

    def on_response(response: "httpx.Response") -> None:
        response.read()
        try:
            body = json.loads(response.content)
        except Exception:
            body = "<non-json>"
        dump("response", status=response.status_code, body=body)

    http_client = httpx.Client(event_hooks={"request": [on_request],
                                            "response": [on_response]})
    return OpenAI(http_client=http_client, **base)


def save_report(text: str) -> Path:
    REPORT_DIR.mkdir(exist_ok=True)
    path = REPORT_DIR / f"rca_{time.strftime('%Y%m%d_%H%M%S')}.md"
    path.write_text(text, encoding="utf-8")
    trace("artifact", str(path))
    return path


def _tool_args(raw):
    """Tool arguments as a dict. Some small models send the JSON object
    encoded twice (a JSON string that holds JSON); decode until it is one."""
    args = json.loads(raw or "{}")
    if isinstance(args, str):
        args = json.loads(args)
    return args if isinstance(args, dict) else {}


def run_live(question: str) -> str:
    client = _make_client()
    small = os.environ.get("LLM_MODEL_SMALL") or os.environ["LLM_MODEL"]
    large = os.environ.get("LLM_MODEL_LARGE") or os.environ["LLM_MODEL"]

    # Phase 1: investigation loop on the small model
    trace("phase-1", f"investigate with {small}")
    messages = [{"role": "system", "content": INVESTIGATOR_PROMPT},
                {"role": "user", "content": question}]
    evidence_blobs: list[str] = []
    with span("investigate", "CHAIN", {"model": small}) as phase:
        _investigate(client, small, messages, evidence_blobs)
        if phase is not None:
            phase.set_outputs({"evidence_records": len(evidence_blobs)})

    report = _write_report(client, large, question, evidence_blobs)
    save_report(report)
    return report


def _investigate(client, small, messages, evidence_blobs) -> None:
    """Phase 1: the small model drives the tool loop."""
    for _ in range(MAX_TURNS):
        resp = client.chat.completions.create(
            model=small, messages=messages, tools=TOOL_SCHEMAS, temperature=0.2)
        msg = resp.choices[0].message
        if not msg.tool_calls:
            messages.append({"role": "assistant", "content": msg.content or ""})
            break
        turn = msg.model_dump(exclude_none=True)
        # Keep each call's arguments as we decoded them: behind the AI
        # gateway the next turn may run on another model, and some chat
        # templates reject a small model's double-encoded arguments.
        for saved in turn["tool_calls"]:
            saved["function"]["arguments"] = json.dumps(
                _tool_args(saved["function"]["arguments"]))
        messages.append(turn)
        for saved in turn["tool_calls"]:
            result = run_tool(saved["function"]["name"],
                              json.loads(saved["function"]["arguments"]))
            evidence_blobs.append(result)
            messages.append({"role": "tool", "tool_call_id": saved["id"],
                             "content": result})


def _write_report(client, large, question, evidence_blobs) -> str:
    """Phase 2: report writing on the large model, evidence-only context."""
    # RCA_DISABLE_THINKING=1 (default) disables hybrid-reasoning token burn
    # for the write-up via vLLM's chat_template_kwargs (verified against
    # Qwen3 on RHOAI MaaS); thinking stays ON for phase-1 tool planning.
    trace("phase-2", f"write report with {large}")
    evidence = "\n\n".join(evidence_blobs)[:24000]
    extra = ({"chat_template_kwargs": {"enable_thinking": False}}
             if os.environ.get("RCA_DISABLE_THINKING", "1") == "1" else None)
    with span("write_report", "CHAIN", {"model": large}) as phase:
        resp = client.chat.completions.create(
            model=large, temperature=0.2,
            max_tokens=int(os.environ.get("RCA_REPORT_MAX_TOKENS", "1200")),
            extra_body=extra,
            messages=[{"role": "system", "content": WRITER_PROMPT},
                      {"role": "user",
                       "content": f"Incident question: {question}\n\nEvidence records:\n{evidence}"}])
        report = resp.choices[0].message.content or ""
        report = flag_unverified_citations(report, evidence)
        if phase is not None:
            phase.set_outputs(report)
    return report


def flag_unverified_citations(report: str, evidence: str) -> str:
    """Every [id] the report cites must be in the evidence the writer saw.
    Anything else is listed under the report, so a reader never trusts it."""
    cited = set(re.findall(r"\[([a-z]+-\d+)\]", report))
    known = set(re.findall(r'"id": "([a-z]+-\d+)"', evidence))
    missing = sorted(cited - known)
    if not missing:
        return report
    trace("check", f"unverified citations: {', '.join(missing)}")
    return (report + "\n\n> **Unverified citations:** " + ", ".join(missing)
            + " are not in the evidence given to the writer.")


def run_offline(question: str) -> str:
    """Deterministic episode: same two-phase shape, no LLM."""
    trace("phase-1", "investigate (offline)")
    incident = json.loads(run_tool("get_incident", {"component": "all"}))
    lead = ([a for a in incident["alerts"] if a["severity"] == "CRITICAL"]
            or incident["alerts"])[0]
    comp = lead["component"].lower()
    q1 = json.loads(run_tool("retrieve_evidence",
                             {"query": lead["type"].replace("_", " ").lower(),
                              "nf": comp, "k": 3}))
    q2 = json.loads(run_tool("retrieve_evidence",
                             {"query": f"{comp} {lead['start_time'][:16]}",
                              "nf": comp, "k": 3}))
    trace("phase-2", "write report (offline template)")
    cites = [r["id"] for r in q1["results"] + q2["results"]][:6]
    deltas = ", ".join(f"{k} {v:+.1f}%" for k, v in lead["kpi_delta_percent"].items())
    report = (
        f"# RCA: {lead['type']} on {lead['component']}\n\n"
        f"## Incident\n{lead['description']} from {lead['start_time']} to "
        f"{lead['end_time']} [alert feed].\n\n"
        f"## Evidence\nKPI movement during window: {deltas or 'see alert feed'} "
        f"[{cites[0] if cites else 'n/a'}]. Correlated records: "
        f"{', '.join('[' + c + ']' for c in cites)}.\n\n"
        f"## Root cause\n{lead['type'].replace('_', ' ').title()} on "
        f"{lead['component']} per alert feed and correlated telemetry.\n\n"
        f"## Recommended remediation\nFollow the matching runbook in course "
        f"101; validate KPIs post-change.\n"
    )
    save_report(report)
    return report


def _enable_mlflow() -> None:
    """Optional: mirror agent traces to MLflow (RHOAI 3.x Experiments tab).

    Same shim as course 101 (see noc_agent.py:_enable_mlflow): RHOAI's
    managed MLflow is workspace-scoped, so with MLFLOW_WORKSPACE set every
    request carries the X-MLFLOW-WORKSPACE header plus a Bearer token from
    MLFLOW_TRACKING_TOKEN or the pod ServiceAccount. Never breaks the loop.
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
            os.environ.setdefault("MLFLOW_TRACKING_INSECURE_TLS", "true")

            from mlflow.utils import rest_utils

            _orig_http_request = rest_utils.http_request

            def _with_workspace(host_creds, endpoint, method, *a, **kw):
                headers = dict(kw.pop("extra_headers", None) or {})
                headers["X-MLFLOW-WORKSPACE"] = workspace
                # RHOAI serves the MLflow API under /mlflow but the OTLP
                # span-ingest route at the server root; rewrite the host for
                # /v1/traces so spans land in the tracking store (required by
                # server-side LLM judges). See 101 counterpart.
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
        mlflow.set_experiment(os.environ.get("MLFLOW_EXPERIMENT", "201-rca-investigator"))
        mlflow.openai.autolog()
        global _MLFLOW
        _MLFLOW = mlflow
        suffix = f" (workspace {workspace})" if workspace else ""
        trace("mlflow", f"autolog enabled -> {uri}{suffix}")
    except Exception as exc:  # tracing must never break the loop
        trace("mlflow", f"disabled ({exc})")


def main() -> None:
    parser = argparse.ArgumentParser(description="RCA Investigator agent")
    parser.add_argument("question", nargs="?",
                        default="Produce an RCA for the most severe current incident in the 5G core.")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    _enable_mlflow()
    with span("rca_agent", "AGENT", {"question": args.question}) as root:
        tag_trace(model_small=os.environ.get("LLM_MODEL_SMALL") or os.environ.get("LLM_MODEL", "offline"),
                  model_large=os.environ.get("LLM_MODEL_LARGE") or os.environ.get("LLM_MODEL", "offline"),
                  mode="offline" if args.offline else "live")
        answer = run_offline(args.question) if args.offline else run_live(args.question)
        if root is not None:
            root.set_outputs(answer)
    print("\n=== RCA Investigator ===")
    print(answer)


if __name__ == "__main__":
    main()
