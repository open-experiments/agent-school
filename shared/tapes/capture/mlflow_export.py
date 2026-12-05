"""Export the agent-school MLflow workspace for a tape capture.

Runs in-cluster as a Job on the 101 image (it has mlflow and the course's
auth shim) under ServiceAccount noc-assistant, with the mlflow-tracking
ConfigMap as env. Prints one JSON document between markers on stdout, so the
capture reads it from the pod log:

    ===MLFLOW-EXPORT-BEGIN===
    {"experiments": [{"meta": {...}, "runs": [...], "traces": [...]}], "registered_models": [...]}
    ===MLFLOW-EXPORT-END===

Bounded on purpose: the newest MAX_RUNS runs and MAX_TRACES traces (with
spans) per experiment. No secrets are read; params/tags are exported as
logged by the courses.
"""
import json, os, sys

sys.path.insert(0, "/opt/app-root/src")
from agent.noc_agent import _enable_mlflow  # noqa: E402  (workspace header + SA token)

MAX_RUNS = int(os.environ.get("MAX_RUNS", "60"))
MAX_TRACES = int(os.environ.get("MAX_TRACES", "6"))

_enable_mlflow()
from mlflow.tracking import MlflowClient  # noqa: E402

c = MlflowClient()
out = {"experiments": [], "registered_models": []}
for e in c.search_experiments(max_results=500):
    meta = {"experiment_id": e.experiment_id, "name": e.name, "artifact_location": e.artifact_location,
            "lifecycle_stage": e.lifecycle_stage, "creation_time": e.creation_time,
            "last_update_time": e.last_update_time, "tags": dict(e.tags or {})}
    runs = []
    for r in c.search_runs([e.experiment_id], max_results=MAX_RUNS, order_by=["attributes.start_time DESC"]):
        runs.append({"info": {"run_uuid": r.info.run_id, "run_name": r.info.run_name, "status": r.info.status,
                              "start_time": r.info.start_time, "end_time": r.info.end_time},
                     "data": {"params": dict(r.data.params), "metrics": dict(r.data.metrics),
                              "tags": {k: v for k, v in r.data.tags.items() if not k.startswith("mlflow.log-model")}}})
    traces = []
    try:
        for t in c.search_traces(locations=[e.experiment_id], max_results=MAX_TRACES, order_by=["timestamp_ms DESC"]):
            traces.append(json.loads(t.to_json()))
    except Exception as ex:  # older servers: no traces API
        traces = [{"error": repr(ex)[:300]}]
    out["experiments"].append({"meta": meta, "runs": runs, "traces": traces})
    print(f"[export] {e.name}: {len(runs)} runs, {len(traces)} traces", file=sys.stderr, flush=True)
try:
    for m in c.search_registered_models(max_results=200):
        out["registered_models"].append({"name": m.name, "description": m.description, "tags": dict(m.tags or {}),
            "latest_versions": [{"version": v.version, "run_id": v.run_id, "status": v.status, "source": v.source}
                                for v in (m.latest_versions or [])]})
except Exception as ex:
    out["registered_models"] = [{"error": repr(ex)[:300]}]
print("===MLFLOW-EXPORT-BEGIN===")
print(json.dumps(out, default=str))
print("===MLFLOW-EXPORT-END===", flush=True)
