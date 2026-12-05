# Phase 28: Release 0.4.0

Phases 11 to 27 built milestone 0.4.0. This phase cuts the release. No new features.

## Do

- Set the version to `0.4.0` in `buildctl/__init__.py` (`__version__`) and in `ui/pyproject.toml`, `drafts/pyproject.toml` and `discover/pyproject.toml`.
- In `CHANGELOG.md`, turn `## [Unreleased]` into `## [0.4.0] - <today's date>`, merge duplicate lines, and open a fresh empty `## [Unreleased]` above it. Add the `[0.4.0]` link definition and point `[Unreleased]` at `v0.4.0...HEAD`.
- Under `## [0.4.0]`, a short note on how the release was made: built by buildctl in phases 11 to 28, and any settings-only commits made by hand on the build branch, each by short hash (find them with `git log`: commits on this branch since the 0.4.0 setup merge that aren't "Complete phase" commits). If there are none, say so. Then the milestone's cost, using these figures exactly. The operator ran `buildctl costs` on the host on 2026-12-04, because a sandboxed phase can't read buildctl's control folder; don't try to run it or reach that folder. Phases 11 to 27: buildctl charged $70.00 at its flat rate; the Claude reviewer reported $76.52; Codex reported 72,066,457 input tokens (70,589,824 of them cached) and 297,908 output tokens, on a plan that bills by usage limits, not per call. Phase 28 itself isn't counted, because it was running when the report was made. Say plainly that reported figures are the agents' word, that they come from agent records the 0.3.0 supervisor kept (which miss pruned attempts, and one Codex call in phase 22 reported no usage), and that the usage log phase 23 added starts recording once 0.4.0 runs the build. Put the same figures in the handoff.
- Make sure the README and the manual name 0.4.0 wherever they name a version, and rebuild the manual.
- Nothing else changes.

## Tests

The version-agreement and changelog tests pass for 0.4.0; the changelog's 0.4.0 section has its provenance note; every existing test passes.

Write the handoff at `docs/handoffs/PHASE_28.md`, including the list of user-visible changes in 0.4.0 with the phase that made each one.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
