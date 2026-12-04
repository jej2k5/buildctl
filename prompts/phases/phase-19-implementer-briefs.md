# Phase 19: Specialist briefs for the implementer

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone. Section "The implementer: one writer, specialists on call", version 1 only.

## Do

- Before the implementer starts, each picked specialist that isn't `reviewer_only` writes a short brief for its area from the phase prompt and the repo: what to watch for, what the repo already does, which tests to add. Read-only, no code. Each is a recorded call with cost `implement_brief`, reserved before any starts. They may run in parallel.
- The implementer gets the briefs with the phase prompt, each labelled with its specialist. Cap each brief's length so briefs can't crowd out the phase prompt; say in the receipt when one was cut.
- Briefs are written to the phase's artifacts and listed in its evidence.
- Version 2 (specialists writing in turn) is out of scope.

## Tests

Briefs are written before the implementer starts and passed to it; `reviewer_only` specialists write none; costs are reserved first; an over-long brief is cut and the receipt says so; no picks means no brief calls.

Write the handoff at `docs/handoffs/PHASE_19.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
