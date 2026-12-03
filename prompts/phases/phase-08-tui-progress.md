# Phase 8: Live progress in the terminal UI

Spec: `docs/planning/live-progress.md`, sections 2 and 3. Phases 6 and 7 built the heartbeat and the web console's progress. This phase brings the same meaning to `ui/buildctl_ui/tui.py`.

## Build

- A spinner on the current step only, advancing about 8 times a second on its own timer, separate from the 2-second data refresh. It runs only while the state is `working`, slows for `quiet` with the same "no output for 6m" words, and stops for `stopped_responding` with the same sentence as the web console.
- Elapsed clocks for the step and the phase, from the heartbeat's start times.
- The same counts line as the web console.
- The new feed row from phase 4 is highlighted once when it arrives.
- Respect Textual's animation setting (`TEXTUAL_ANIMATIONS=none`): no spinner, clocks still count. Plain text only, so it works over SSH.
- Words from the shared constants, never re-typed.

Update the manual's terminal UI description, rebuild it, and add a `CHANGELOG.md` line.

## Tests

Pilot tests against the demo: fresh, quiet, stale and absent heartbeats each produce the right words; a stale heartbeat stops the spinner timer; `TEXTUAL_ANIMATIONS=none` shows no spinner; clocks advance. Every existing test still passes.

Write the handoff at `docs/handoffs/PHASE_8.md`.

**Tests (operator note, 2026-12-03):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note, 2026-12-03):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and buildctl's secret scan stops any phase that changes them. Put new tests in a new test file.
