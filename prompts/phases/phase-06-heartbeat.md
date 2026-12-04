# Phase 6: Supervisor heartbeat

Spec: `docs/planning/live-progress.md`, section 1. Read "The honesty constraint" first: no UI may show a build as working unless buildctl actually knows it is.

## Build

While a build runs, the supervisor writes `heartbeat.json` in the build's control folder (the same folder as `state.json`) every 5 seconds: the time, its process ID, the current phase, the current step, and when that step started.

- A separate file. It is never part of `state.json`, the audit chain or any digest, so writing it changes nothing audited. Write it atomically (temp file and rename).
- Written from the supervisor's own loop or a small thread owned by it, so it stops when the supervisor stops. A killed supervisor leaves a stale heartbeat, never a fresh one.
- Deleted on a clean exit.
- A read function in the kernel's read model (`buildctl/supervisor/inspect.py`) returns one of four states from the file and the clock: `working` (fresh, under 15 seconds, and the process is alive), `quiet` (fresh, but no agent or gate output for over 5 minutes; use agent evidence's last output time when recording is on, and the step start otherwise), `stopped_responding` (stale, or the process is gone), `absent`. Include the step start time so both UIs can show the same elapsed clock.

Standard library only; the kernel stays dependency-free. Document the file and the four states in the manual's running-and-watching chapter, rebuild the manual, and add a `CHANGELOG.md` line.

## Tests

The heartbeat is written while running and refreshed; it is deleted on a clean exit; a supervisor killed mid-run leaves a heartbeat the read model reports as `stopped_responding` once stale; each of the four states comes out of the read function for a crafted file and clock; nothing in `state.json` or the audit log changes because of the heartbeat. Every existing test still passes.

Write the handoff at `docs/handoffs/PHASE_6.md`.

**Tests (operator note, 2026-12-03):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note, 2026-12-03):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and buildctl's secret scan stops any phase that changes them. Put new tests in a new test file.
