# Phase 18: One combining review gives the verdict

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone. Section "The reviewer: parallel specialists, one verdict", step 3, and "Open questions, settled" on the shared step.

## Do

- After the specialist reviews, one combining review call (reviewer role, `review_combine` cost) gets every specialist's findings and the outline. Its brief: look only at what falls between areas (a contract changed in one area and used in another, a migration and the code that assumes it, a check in one layer relied on in another), merge duplicate findings by `claim_key`, and give the single pass or fail.
- Its verdict is the phase's verdict. Debates over a finding pit the builder against the specialist that raised it, as today.
- Build the combining step as its own function with an input that isn't specific to specialists (a list of partial reviews plus an outline), so chunked review in `docs/planning/large-changes.md` can feed it later. Say so in a docstring.
- A phase with no picks skips the combining call entirely.
- Show the combining review and its merges in the receipt.

## Tests

Duplicates merge by `claim_key` keeping the specialist labels; the combining verdict overrides the individual ones both ways; its cost is reserved with the specialist calls; no picks means no combining call; the step accepts partial reviews that didn't come from specialists.

Write the handoff at `docs/handoffs/PHASE_18.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
