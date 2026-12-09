# Phase 52: Release 0.5.0

## Objective

Cut release 0.5.0 with the version, changelog and a manual that matches. No new features.

Set the version to 0.5.0 in `buildctl/__init__.py`, `ui/pyproject.toml`, `drafts/pyproject.toml` and `discover/pyproject.toml`. Turn Unreleased into 0.5.0 with today's date, open a fresh Unreleased, fix the link definitions. Add a note on how the release was made, naming any hand commits on the build branch by short hash, or saying there were none. No cost figures; the operator adds them to the release notes. Don't run the release check; the operator runs it on the host before sign-off. Rebuild the manual.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-8**: Everything ships in 0.5.0: project history, drafting and approval, rulings as lessons, delivery to the builder and reviewer, sharing between projects, delivery to discovery and specialists, and showing whether each lesson is working so stale ones can be retired. JJ: "I want all in this release".

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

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
- `docs/handoffs/PHASE_52.md`

## Acceptance

- `docs/handoffs/PHASE_52.md` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c 'import sys, buildctl; sys.exit(buildctl.__version__ != '"'"'0.5.0'"'"')'` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c 'import re, sys; ok = all(re.search(r'"'"'^version = "0\.5\.0"'"'"', open(p).read(), re.M) for p in ('"'"'ui/pyproject.toml'"'"', '"'"'drafts/pyproject.toml'"'"', '"'"'discover/pyproject.toml'"'"')); sys.exit(not ok)'` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c 'import re, sys; t = open('"'"'CHANGELOG.md'"'"').read(); u = re.search(r'"'"'^## \[Unreleased\]'"'"', t, re.M); v = re.search(r'"'"'^## \[0\.5\.0\] - \d{4}-\d{2}-\d{2}\n(.*?)(?=^## \[)'"'"', t, re.M | re.S); sys.exit(not (u and v and u.start() < v.start() and v.group(1).strip()))'` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen.
