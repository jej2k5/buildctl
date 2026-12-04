# Phase 13: The UIs run the installed buildctl, not the folder's

The web console and terminal UI run every action as `[sys.executable, "-m", "buildctl", "--repo", ...]` (`_command` in `ui/buildctl_ui/actions.py`), with no working folder set. Started inside a buildctl checkout, `python -m` puts the current folder first on the import path, so the action runs the checkout's code instead of the installed buildctl. During 0.3.0 this pinned the wrong kernel three times and made approvals fail ("buildctl changed since the commit was pinned").

## Do

- Every subprocess the UIs start for `buildctl`, `buildctl-drafts` or `buildctl-discover` must import the same installed packages the UI itself imported, whatever folder the UI was started from. Use `-I` (isolated mode) or `-P` plus an explicit working folder outside the repo, and pass through only the environment those programs need (keep `BUILDCTL_STATE_DIR`).
- If isolated mode drops something an action relies on (an environment variable, a user site package), handle it explicitly rather than turning isolation back off.
- At startup, if the UI's own `buildctl` was imported from inside the repo it governs, show a plain-words warning in both UIs: "This UI is running buildctl from the repo folder, not the installed copy. Pins and approvals may use the wrong version. Start it from another folder."
- Document both in the manual's console chapter.

## Tests

- With a fake `buildctl` package placed in a temporary repo folder and the UI's working folder set there, an action's subprocess imports the installed package, not the fake one.
- The command line for each action includes the isolation flag and an explicit working folder.
- The warning appears when the UI's `buildctl` module lives inside the governed repo, and not otherwise.

Write the handoff at `docs/handoffs/PHASE_13.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
