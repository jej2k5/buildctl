# Phase 11: Guard every terminal UI lookup against startup and shutdown

The terminal UI (`ui/buildctl_ui/tui.py`) looks widgets up with `query_one` from event handlers, background workers and timers. Any of those can run before the screen is mounted or after it's torn down, and `query_one` then raises (`NoMatches`, `ScreenStackError`) and the app dies. Phase 10 fixed two handlers. `render_plan` (`#plan-view`) still crashes: `uitests.test_tui_live_progress.LiveTerminalProgress.test_new_activity_row_highlights_once` failed 1 run in 3 after 0.3.0 with `WorkerFailed: NoMatches("No nodes match '#plan-view'")`. A test that fails at random stops phases at the gate, so this goes first.

## Do

- Find every widget lookup reachable from a handler, worker, timer or callback in `tui.py` (and any module it imports from `ui/buildctl_ui/`). Make each one safe when its widget isn't there: do nothing and return. One small helper used everywhere is better than a try/except at each site.
- A worker that renders after the app has begun shutting down must not raise. Check `render_model`, `render_plan`, the activity, findings, files and docs renderers, and the progress and highlight timers.
- Don't change what the UI shows when everything is mounted.

## Tests

- A test that drives each guarded renderer and handler with its widget absent, before mount and after unmount, and asserts nothing raises. It must fail without the fix.
- A test that starts the app, triggers a refresh, and closes the app while the refresh worker is still running, repeated at least 20 times inside the one test, with no exception.
- Run `python scripts/run_tests.py` three times in a row; all three must pass. Report each result in the handoff.

Write the handoff at `docs/handoffs/PHASE_11.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
