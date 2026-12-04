# Phase 9: Release 0.3.0

Phases 0 to 8 built milestone 0.3.0. This phase cuts the release. No new features.

## Do

- Set the version to `0.3.0` in `buildctl/__init__.py` (`__version__`) and in `ui/pyproject.toml`, `drafts/pyproject.toml` and `discover/pyproject.toml` (they move to 0.3.0 too, so the packages ship together).
- In `CHANGELOG.md`, turn `## [Unreleased]` into `## [0.3.0] - <today's date>`, keep the lines the phases added (merge duplicates, fix wording so each line says what a user gets), and open a fresh empty `## [Unreleased]` above it.
- Make sure the README and the manual name 0.3.0 wherever they name a version, and describe generated files, the terminal phase detail and live progress where those chapters belong. Rebuild the manual (`python docs/build.py`); its version stamp must read 0.3.0.
- Nothing else changes.

## Tests

A test that the four version strings agree and match the changelog's newest release. The changelog test from phase 0 still passes. Every existing test still passes.

Write the handoff at `docs/handoffs/PHASE_9.md`, including the list of user-visible changes in 0.3.0 with the phase that made each one.

**Tests (operator note, 2026-12-03):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note, 2026-12-03):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and buildctl's secret scan stops any phase that changes them. Put new tests in a new test file.
