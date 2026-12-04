# Phase 27: A seeded-bug benchmark for specialists

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone. Section "Proof", the benchmark, and "Decided 2026-12-04, later: real cost comes before the benchmark", rule 7.

Specialists earn their cost only if they catch more. Build the benchmark; the operator runs the paid comparison.

## Do

- A fixture repo under `benchmarks/specialists/` with one phase's change that has known bugs planted: at least two inside single areas (for example a UI bug and a data bug) and at least two between areas (an API contract changed on one side only, a migration the code doesn't match). A machine-readable answer key lists each bug, its files and its area.
- A script `scripts/benchmark_specialists.py` that runs the review two ways against the fixture with the installed buildctl, generalist alone and specialists plus combining review, and scores each against the answer key: bugs caught, false findings, reported cost in dollars per bug caught, and Codex tokens. Cost comes from the usage log phase 23 added, never from the flat-rate cost ledger, whose numbers are estimates. Run the specialist side twice, with the prompt cache on and off (phase 25's setting), and report both. It writes a short report.
- The script refuses to start without `--spend` and prints the expected cost first, because it makes real model calls. Tests use fake agents only.
- Document how to run it in `benchmarks/specialists/README.md`.

## Tests

The answer key matches the fixture; scoring with fake agents that catch known subsets gives the right counts; the script refuses without `--spend`; no network or model call happens in tests.

Write the handoff at `docs/handoffs/PHASE_27.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
