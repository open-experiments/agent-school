# Course tape format (v2)

The lab player (`docs/portal/index.html`) reads one JSON file per course:
`docs/portal/tapes/<course>-rome.json`. `docs/portal/build_rome36.py` writes it from the
raw captures in this folder and the course's `MANUAL.md`. Don't edit tapes by hand:
change the builder or the manual, then rebuild.

## Rules

1. **Captured, never invented.** Everything shown comes from a capture. The one exception is
   `oc` echo lines (`namespace/x created`) for steps whose pods were gone before capture. Those
   are marked `reconstructed` and the player prints them in italics.
2. **One step per manual step.** Step titles and the Why / Do / Expect text are copied from
   `MANUAL.md`, so the manual and the lab cannot drift apart.
3. **Gated, not diffed.** Assets hold the final state. Each step names what it *reveals*; the
   player hides those objects until the step has run, so any step can be opened directly.

## Shape

```text
tape
├─ tapeVersion: 2, course, title, cluster, platform, capturedAt
├─ project?, projectNote?        (only when the course is not in agent-school, e.g. 102 → openshell)
├─ steps[]
│   ├─ id "202-5", n, title, why, do, expect     (from MANUAL.md)
│   ├─ cmds[]   {cmd, out: [[ms, line]], reconstructed}  or  {cmd, log: "<logs key>"}
│   ├─ playback
│   │   ├─ dashboard {panel, note}   panel the "Take me there" button opens; note shown on it
│   │   └─ reveal []                 asset keys this step creates (see Gating)
│   └─ check?   {asset, path, equals}   optional verify against assets.resources
└─ assets
    ├─ resources {key: slim object}  kind, metadata (name, namespace, created), key status fields
    ├─ logs {key: [[ms, line]]}      trimmed, timestamps turned into replay offsets
    ├─ models[]                      MaaS models and course predictors (Deployments tab)
    ├─ registry[]                    model registry entries
    ├─ mlflow {experiments[]}        each {meta, runs[], traces[]}
    ├─ mcp, aiGateway, maasPlans     shared platform views
    ├─ jobsTimeline[]                {name, status, after: step n}
    └─ course extras                 featureViews, savedDatasets (101), pipelineRuns (202), agents (102)
```

## Panels

`panel` is one of: `resources`, `featurestore`, `experiments`, `runs`, `workloads`, `registry`,
`deployments`, `pipelines`, `jobs`, `mcp`, `assets`, `maas`, `agents`.

## Gating

A `reveal` entry is either a resource key (`isvc`, `sandbox`, `dep-judge`), a whole view
(`registry`, `agents`, `pipelineRuns`), or a prefixed MLflow item:

| Entry | Unlocks |
|---|---|
| `exp:<experiment>` | that experiment's runs |
| `trace:<experiment>` | that experiment's traces |
| `judged:<experiment>` | the judge's assessments on those traces |

Models carry an optional `reveal` too (shown only after that key is revealed) and `via`
(a grey label such as `AI gateway`).

## Rebuild and verify

```bash
docs/tests/run.sh     # Playwright suites, then rebuilds all nine tapes and diffs them byte for byte
```

The exact capture inputs for each course are in `run.sh` and in this folder's `README.md`.
