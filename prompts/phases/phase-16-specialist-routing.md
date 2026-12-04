# Phase 16: Route the review to specialists, with a coverage check

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone. Section "Run time", reviewer.

## Do

- Before review, buildctl routes each changed file to every specialist the phase picked whose `paths` match it. A file no picked specialist covers goes to the generalist reviewer.
- Coverage is checked, not hoped for: if any changed file would be read by no reviewer, the review doesn't run and the phase stops with a new stop code `REVIEW_COVERAGE_GAP` naming the files. Add it to the stop reference.
- Record the routing (file to reviewers) in the phase's evidence and in review coverage, so the receipt says who read each file.
- A phase with no picks routes everything to the generalist, as today.
- Also build the outline every reviewer will get: every changed file and the symbols changed in it, from the delta, with no model call.

This phase routes and records. The reviews themselves still run as today (one generalist call) until phase 17; routing to specialists just records who will read what.

## Tests

Routing by glob; a file matching two specialists goes to both; uncovered files go to the generalist; a coverage gap stops with `REVIEW_COVERAGE_GAP`; the receipt lists the routing; the outline lists changed files and symbols; no picks means unchanged behaviour.

Write the handoff at `docs/handoffs/PHASE_16.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
