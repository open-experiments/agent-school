# Regression suite

Playwright end-to-end checks for the Agent School site and the interactive lab portal,
born out of the July 2026 QA rounds, moved to the Rome (RHOAI 3.6) tapes in December 2026. Run before pushing changes to
`docs/` or the tapes.

## On every push

[`.github/workflows/evidence-gate.yml`](../../.github/workflows/evidence-gate.yml) runs this suite, the secret scan, `shared/ci/replay.py`, which replays the offline episodes of 101, 201 and 202 against the golden traces in `shared/ci/golden/`, and `shared/ci/rails.py`, which checks the safety rails of 301 and 302 (arbiters, gates, rollback verdict, cell-sleep simulation) against their goldens without a cluster. After a reviewed behavior change, refresh the goldens with `--update` on either script (201 needs its knowledge service running; see the script header; `rails.py` needs `jax[cpu]`).

## Run everything

```bash
npm i playwright && npx playwright install chromium   # once
docs/tests/run.sh
```

Set `CHROMIUM_PATH` to use a pre-installed Chromium instead of Playwright's download,
and `PORT` to serve on something other than 8777.

## What each suite covers

| Suite | Covers |
|---|---|
| `site.test.js` | Course cards (nine courses: durations, badges, links), the RHOAI 3.6 section, detail pages, publications, scroll behavior, the Roadmap view (4xx cards, gated steps, slide viewer, deck downloads, next-strip) |
| `portal-core.test.js` | The nine Rome (RHOAI 3.6) tapes: full E2E with every step verified, step gating (101 sweep, 202 registry), shared MaaS models plus each course's predictor on Deployments, 102's `openshell` project and sandbox agent, no key in the 102 replay, bad-tape handling, zero page errors |
| `extended.test.js` | Full E2E of all nine tapes + every nav page, per-course detail integrity (four links each, lab link `-rome`), keyboard a11y, noopener, portal edge cases, tape-param XSS probe, mobile notice, 404 content |
| `run.sh` (first stage) | `shared/scan-secrets.sh` — no credentials, personal e-mail or forbidden paths in what git would commit, including inside the tape captures |
| `run.sh` (second stage) | `shared/ci/consistency.py` — every course has the same parts (README, MANUAL, QA, architecture, video, poster, tape), every list of courses agrees, each MANUAL follows the template and matches its tape, every relative Markdown link resolves |
| `run.sh` (duration stage) | `video/sync-durations.py --check` — site/tests/READMEs vs mp4 durations |
| (both portal suites) | load tapes with `&pace=instant`, which replays each step without the typing delays: the full run takes about 30 s instead of about 6 minutes |
| `run.sh` (final stage) | All nine tapes regenerate byte-identical from the Rome captures in `shared/tapes/` via `docs/portal/build_rome36.py` |
