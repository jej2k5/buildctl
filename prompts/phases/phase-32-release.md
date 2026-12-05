# Phase 32: Release 0.4.1

Phases 29 to 31 built the rest of milestone 0.4.1. This phase cuts the release. No new features.

## Do

- Set the version to `0.4.1` in `buildctl/__init__.py` (`__version__`) and in `ui/pyproject.toml`, `drafts/pyproject.toml` and `discover/pyproject.toml`.
- In `CHANGELOG.md`, turn `## [Unreleased]` into `## [0.4.1] - <today's date>`, merge duplicate lines, and open a fresh empty `## [Unreleased]` above it. Add the `[0.4.1]` link definition and point `[Unreleased]` at `v0.4.1...HEAD`.
- Under `## [0.4.1]`, replace the existing "Made by hand, not by a buildctl phase." line with a short note on how the release was made. Three fixes were made by hand on `main` before the build: `4dde945` (refuse a Python the sandbox can't run, dollars to the cent) and `fd7ac1b` (stop when the sandbox can't start a check). buildctl built phases 29 to 32. Name any settings-only commits made by hand on the build branch, each by short hash (commits on this branch since the 0.4.1 setup merge that aren't "Complete phase" commits). If there are none, say so.
- Don't put cost figures in the changelog. A sandboxed phase can't read buildctl's control folder; the operator adds the cost to the release notes by hand. Don't try to run `buildctl costs` or reach that folder.
- Don't run the release check. It needs the host. The operator runs it before signing off this phase.
- Make sure the README and the manual name 0.4.1 wherever they name a version, and rebuild the manual.
- Nothing else changes.

## Tests

The version-agreement and changelog tests pass for 0.4.1; the changelog's 0.4.1 section has its provenance note; every existing test passes.

Write the handoff at `docs/handoffs/PHASE_32.md`, including the list of user-visible changes in 0.4.1, each with the phase or hand commit that made it.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
