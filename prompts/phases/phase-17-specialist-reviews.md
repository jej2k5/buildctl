# Phase 17: Specialist reviews in parallel, each budgeted

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone. Sections "Run time" and the budget rule.

## Do

- For a phase with picks, run one review call per picked specialist, in parallel, read-only, each with: the phase brief, its own brief, its skills, the files routed to it, and the outline from phase 16. The generalist reviews the files no specialist covers.
- Each specialist call is an ordinary buildctl agent call with the reviewer role's CLI, login and pinned tool list: its own operation id, record, receipt row and cost line (`review_specialist`). Reserve every call against the daily cap before any of them starts; if the cap can't cover them all, start none and stop with the existing budget stop.
- Findings carry the specialist that raised them.
- Parallel calls must not share a workspace, temp folder or output file.
- Until phase 18 exists, the phase's verdict is the strictest of the individual verdicts; phase 18 replaces that with the combining review.

## Tests

Use fake agent executables, as the existing review tests do. Calls run concurrently; each gets only its routed files plus the outline; costs are reserved before any call starts and a short budget starts none; each call has its own record and receipt row; findings are labelled by specialist; no picks means one generalist call as today.

Write the handoff at `docs/handoffs/PHASE_17.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
