# Phase 4: Terminal phase detail, what agents did

Spec: `docs/planning/tui-phase-detail.md`. Read it, `DESIGN.md` and `PRODUCT.md`'s plain words first. The web console's phase view is the reference (`ui/buildctl_ui/web/app.js`, `activityPanel`); the terminal UI is `ui/buildctl_ui/tui.py`.

## Build

In the Phases tab's detail pane, below the step track, a **What agents did** section:
- A table with the web feed's columns (time, agent, what it did, on what, exit code, source), newest first, from `Build.activity` for the highlighted phase.
- "buildctl saw" and "agent says" in the same words as the web console, with "buildctl saw" visually distinct.
- The record's flags above the table.
- Enter on a row opens the full record (`Build.record`) in a scrollable pane; Escape returns to the table.
- When recording is off, the same sentence the web console shows, including how to turn it on. When nothing is recorded yet, the web console's empty sentence.
- Long values truncate within the column; the full value is one Enter away. The table never wraps at 80 columns.

Read-only. Words come from shared constants (`ui/buildctl_ui/words.py` or the existing dictionaries), so the two UIs say the same thing. Move a shared label there rather than duplicating it.

Add a `CHANGELOG.md` line. If the manual's terminal UI chapter describes the Phases tab, update it and rebuild (`python docs/build.py`).

## Tests

Terminal UI tests in `ui/uitests/`, driving the app with Textual's test pilot against the demo builds (`buildctl_ui.demo.build_temporary`), as `test_tui_decide.py` does: the feed's rows match `Build.activity` for the phase; Enter shows the record and Escape returns; recording off shows the sentence; an 80-column run renders without wrapping the table. Every existing test still passes.

Write the handoff at `docs/handoffs/PHASE_4.md`.

**Tests (operator note, 2026-12-03):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note, 2026-12-03):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and buildctl's secret scan stops any phase that changes them. Put new tests in a new test file.
