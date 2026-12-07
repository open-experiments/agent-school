#!/usr/bin/env python3
"""Evidence gate: replay each course's offline episode and compare its structure
with a golden trace, so wording may change but behavior may not.

Compared: the tool-call sequence with its arguments (101, 201), the evidence
ids the report cites (201), and every case decision with its reason (202).
Not compared: timestamps, random case ids, and the prose around them.

  python3 shared/ci/replay.py            # check (exit 1 on any drift)
  python3 shared/ci/replay.py --update   # rewrite the goldens after a reviewed change

201 needs its knowledge service on RAG_URL (default http://127.0.0.1:8201):
  (cd 201-rca-investigator && python3 -m uvicorn backend.rag_service:app --port 8201 &)
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).resolve().parent / "golden"

EPISODES = {
    "101": ("101-noc-assistant", ["agent/noc_agent.py", "--offline", "What is wrong in the core right now?"]),
    "201": ("201-rca-investigator", ["agent/rca_agent.py", "--offline"]),
    "202": ("202-fraud-triage", ["agent/triage_agent.py", "--offline"]),
}
TOOL_CALL = re.compile(r"tool-call\s+(\w+)\((.*)\)\s*$")


def tool_calls(out):
    return [[m.group(1), json.loads(m.group(2))] for m in map(TOOL_CALL.search, out.splitlines()) if m]


def signature(course, out):
    if course == "101":
        last = [l for l in out.splitlines() if l.startswith("Recommended next action:")]
        return {"tool_calls": tool_calls(out), "runbook": re.findall(r"follow (\S+);", "".join(last))}
    if course == "201":
        report = out.split("=== RCA Investigator ===", 1)[-1]
        return {"tool_calls": tool_calls(out),
                "cited_ids": sorted(set(re.findall(r"\[((?:alert|amf|smf|upf)-\d+)\]", report))),
                "title": next((l for l in report.splitlines() if l.startswith("# RCA:")), "")}
    if course == "202":
        decisions = [m.groups() for m in re.finditer(r"^\[decide\]\s+case-\w+ -> (\w+) \(([\w-]+)\)", out, re.M)]
        labels = re.findall(r"^--- case-\w+ \(true_label=(\d)\) ---", out, re.M)
        total = re.search(r"^TRIAGE_OK (\{.*\})", out, re.M)
        return {"cases": [{"true_label": int(l), "decision": d, "reason": r} for l, (d, r) in zip(labels, decisions)],
                "totals": json.loads(total.group(1)) if total else None}
    raise KeyError(course)


def main():
    update = "--update" in sys.argv
    failed = False
    for course, (folder, argv) in EPISODES.items():
        run = subprocess.run([sys.executable, *argv], cwd=ROOT / folder, capture_output=True, text=True, timeout=300)
        if run.returncode != 0:
            print(f"FAIL | {course} offline episode exited {run.returncode}\n{run.stderr[-2000:]}")
            failed = True
            continue
        got = signature(course, run.stdout)
        path = GOLDEN / f"{course}.json"
        if update:
            path.write_text(json.dumps(got, indent=2) + "\n", encoding="utf-8")
            print(f"UPDATED | {path.relative_to(ROOT)}")
            continue
        want = json.loads(path.read_text(encoding="utf-8"))
        if got == want:
            print(f"PASS | {course} offline episode matches its golden trace")
        else:
            failed = True
            print(f"FAIL | {course} drifted from {path.relative_to(ROOT)}")
            for key in want:
                if got.get(key) != want[key]:
                    print(f"  {key}:\n    want {json.dumps(want[key])[:400]}\n    got  {json.dumps(got.get(key))[:400]}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
