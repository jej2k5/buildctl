# Phase 5: Terminal phase detail, findings, calls, files, docs

Spec: `docs/planning/tui-phase-detail.md`. Phase 4 added the activity feed. This phase adds the rest, in the spec's order, to the Phases tab's detail pane in `ui/buildctl_ui/tui.py`.

## Build

1. **Findings:** the phase's open findings, with severity, the claim, file and line, as the web console's `findingsPanel` shows them.
2. **Agent calls:** add the start time and the duration to today's lines.
3. **Files:** the files the agents wrote for the phase (`Build.read_artifact` and what the web console's `artifactsPanel` lists). Enter opens one read-only in a scrollable pane; Escape returns.
4. **Docs:** the documentation role's report (`Build.documentation`) when documentation is on; nothing when it is off.

While a phase is running, the detail pane refreshes with the rest of the terminal UI. Everything stays read-only, uses the shared words, and fits 80 columns.

Update the manual's terminal UI description if it covers the Phases tab, rebuild it, and add a `CHANGELOG.md` line.

## Tests

For a demo phase with findings, calls, files and a docs report, each section's content matches what `/api/activity`, `/api/record`, `/api/artifact` and `/api/documentation` return for the same phase (call `Build` directly; it backs both). Enter and Escape work on files. 80 and 160 columns render. Every existing test still passes.

Write the handoff at `docs/handoffs/PHASE_5.md`.

**Tests (operator note, 2026-12-03):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note, 2026-12-03):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and buildctl's secret scan stops any phase that changes them. Put new tests in a new test file.
