# Phase 7: Live progress in the web console

Spec: `docs/planning/live-progress.md`, sections 2 and 3. Phase 6 added the heartbeat and its four states to the read model. Follow `DESIGN.md`: occupancy blue only for work in flight, plain words, the existing reduced-motion rule in `ui/buildctl_ui/web/app.css`.

## Build

In `ui/buildctl_ui/web/` (`app.js`, `app.css`):
- **One moving thing.** In the step track, only the current step animates, with a slow pulse, and only while the state is `working`. `quiet` slows it and shows "no output for 6m" (the real figure) beside it. `stopped_responding` stops it and says "buildctl stopped responding at 14:02" (the real time) with the same hint the stop panel gives. `absent` shows no motion.
- **Elapsed clocks** on the current step and the phase, ticking every second from the heartbeat's start times, so a reload or a second console shows the same numbers.
- **Progress as counts,** never a percentage or a finish time: "Phase 14 of 20 · step 3 of 6 (Review)".
- **New activity arrives visibly:** a new row in the "What agents did" feed slides in once.
- Opacity and transform only, ease-out, no bounce. Under `prefers-reduced-motion`, the pulse becomes a fixed "in progress" marker and clocks still count.
- The three states' words come from the shared words the terminal UI also uses (`ui/buildctl_ui/words.py`).

Add a running scenario to the demo builds (`ui/buildctl_ui/demo.py`) that can show each state, if one doesn't exist. Update the console chapter of the manual, rebuild it, and add a `CHANGELOG.md` line.

## Tests

UI tests: each heartbeat state produces the right words and classes in the rendered model; a stale heartbeat stops the animation; counts read correctly; the reduced-motion rule covers the new animation. Every existing test still passes.

Write the handoff at `docs/handoffs/PHASE_7.md`.

**Tests (operator note, 2026-12-03):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note, 2026-12-03):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and buildctl's secret scan stops any phase that changes them. Put new tests in a new test file.
