# Phase 21: The roadmap review checks the picks

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone. Section "The roadmap review checks".

## Do

- `check` in `discover/buildctl_discover/check.py` fails while: a pick names a specialist not in the roster or has no reason; a phase picks more than the limit; a roster entry no phase picks.
- The roadmap review protocol (`discover/buildctl_discover/protocol/roadmap-review.md`) asks the reviewer to flag any brief that tries to loosen a rule (widen allowed paths, turn on a tool, skip review or tests) as HIGH, and to raise a finding when a phase whose allowed paths touch authentication, the sandbox, secrets, networking or governance code picks no security specialist.
- Results show in the discovery record and session view like other check results.

## Tests

Each failing rule in `check`; a clean roadmap with picks passes; the review protocol text names both review rules; a roadmap without specialists checks exactly as today.

Write the handoff at `docs/handoffs/PHASE_21.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
