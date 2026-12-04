# Phase 15: Specialists in build.yaml, pinned

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone.

## Do

- Accept the config shape in the spec: a top-level `specialists` roster, a per-phase `specialists` list of `{name, reason}`, `limits.max_specialists_per_phase` (default 6), and the `operation_cost_usd` keys `review_specialist`, `review_combine` and `implement_brief`.
- Validate it in `buildctl/supervisor/phases.py` with plain-words errors: a pick naming a specialist not in the roster, an empty reason, too many picks, a brief path outside `prompts/specialists/` or missing, a bad `paths` glob, an unknown skill.
- `trust init` pins the roster and every brief file, as it pins phase prompts. Changing a brief after pinning is caught the same way.
- No roster and no picks means today's behaviour exactly: same validation result, same digests, same run.
- `buildctl inspect` and `buildctl validate` show each phase's picks.
- Document the keys in `docs/08-reference.md`.

This phase only reads and pins the config. Nothing runs a specialist yet.

## Tests

Each validation error above; pinning covers the briefs; a changed brief is refused after pinning; a config without specialists produces the same pinned digest as before this phase; `inspect` shows the picks.

Write the handoff at `docs/handoffs/PHASE_15.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
