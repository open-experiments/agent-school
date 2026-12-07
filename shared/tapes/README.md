# Cluster tapes

The interactive labs replay real clusters. A **tape** is a sanitized snapshot of the
Rome cluster (Red Hat OpenShift AI 3.6), taken while each course ran. Nothing in the
player is synthetic: every object, log line and MLflow run comes from a capture here.

```mermaid
flowchart LR
  A[Rome cluster<br/>RHOAI 3.6] -->|capture.js in a<br/>logged-in console tab| B[rome36-tape-*.json.gz<br/>raw captures]
  B -->|docs/portal/build_rome36.py<br/>+ course MANUAL.md| C[docs/portal/tapes/&lt;course&gt;-rome.json]
  C -->|docs/portal/index.html| D[Interactive lab]
```

## Files

| File | What it is |
|---|---|
| `rome36-tape-raw.json.gz` | Base capture, Dec 5 2026: all course namespaces plus the platform (AI gateway, MaaS, MCP, registry, MinIO) |
| `rome36-tape-<course>.json.gz` | One capture per course, taken right after that course's run. The 101 capture (evening, Dec 5) also holds the 302 eval re-run after the judge fix |
| `MANIFEST.json` | Index of every capture: objects by namespace and kind, log streams, MLflow experiments, registered models |
| `TAPE-SCHEMA.md` | The course-tape format the player reads |
| `capture/` | The capture scripts (`capture.js`, `console-helpers.js`, `mlflow_export.py`) |
| `venice-tape-raw.json.gz`, `rome-tape-raw.json.gz` | July 2026 captures (RHOAI EA), kept for history; no current tape uses them |

## Build a course tape

Each tape is the base capture, plus its course capture, plus the 3.6 platform refresh
(namespaces `telco-aix` and `models-as-a-service`, taken from the 301 capture):

```bash
T=shared/tapes
PLAT="$T/rome36-tape-301.json.gz:telco-aix+models-as-a-service"
python3 docs/portal/build_rome36.py 202 \
  $T/rome36-tape-raw.json.gz,$T/rome36-tape-202.json.gz,$PLAT \
  202-fraud-triage/MANUAL.md docs/portal/tapes/202-rome.json
```

Append `:mlflow` to a capture to take only its MLflow export (302 uses this for its
eval re-run). `docs/tests/run.sh` lists the exact inputs for all six courses and
checks that every shipped tape rebuilds byte-identical.

## Sanitization

The capture never reads Secrets. Env values whose names look like credentials are
redacted, `last-applied` annotations are dropped, and each file was scanned before
commit for keys, bearer tokens, JWTs and password-bearing URLs (none found). Cluster
hostnames stay on purpose: the tapes document a real deployment.

## Take a new capture

Open the OpenShift console as a cluster admin and paste `capture/console-helpers.js`
and `capture/capture.js` into the browser's developer console. Then:

```js
await runExport();   // MLflow export Job (mlflow_export.py) runs in-cluster under the course ServiceAccount
const cap = await tapeCapture({cluster: 'rome', namespaces: ['agent-school', 'telco-aix'],
                               mlflowJob: {ns: 'agent-school', name: 'tape-mlflow-export'}});
cap.raw.errors;      // should be []
await tapeDownload(cap.text, 'rome36-tape-<course>.json.gz');   // to Downloads; scan it, then move it here
```

No token leaves the cluster: MLflow data arrives through the export Job's log.
