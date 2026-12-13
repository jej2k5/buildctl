# Phase 56: Release 0.5.2

## Objective

Cut release 0.5.2 with the version, changelog and a manual that matches. No new features.

Set the version to 0.5.2 in `buildctl/__init__.py`, `ui/pyproject.toml`, `drafts/pyproject.toml` and `discover/pyproject.toml`. Turn Unreleased into 0.5.2 with today's date, open a fresh Unreleased, fix the link definitions. Add a note on how the release was made, naming any hand commits on the build branch by short hash, or saying there were none. No cost figures; the operator adds them to the release notes. Don't run the release check; the operator runs it on the host before sign-off. Rebuild the manual.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

Milestone 0.5.2: how it works diagrams on the site (phase 55). No new features.

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/diagrams/README.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `buildctl/__init__.py`
- `ui/pyproject.toml`
- `drafts/pyproject.toml`
- `discover/pyproject.toml`
- `README.md`
- `tests/`
- `ui/uitests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_56.md`

## Acceptance

- `docs/handoffs/PHASE_56.md` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `buildctl.__version__` is `0.5.2`, and `ui/`, `drafts/` and `discover/` declare version 0.5.2 (see `build.yaml`).
- `CHANGELOG.md` has a dated, non-empty `## [0.5.2]` section below `## [Unreleased]` (see `build.yaml`).
- The README still links every manual chapter, and every caption on the diagram page has a recorded clip (see `build.yaml`).
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen.
