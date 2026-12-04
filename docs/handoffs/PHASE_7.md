# Phase 7 handoff

The web console uses the supervisor heartbeat to pulse the current step. Quiet work pulses more slowly and shows the minutes since output. A stale heartbeat stops the pulse and directs the operator to `buildctl status`. A missing heartbeat leaves the track still.

The track counts the phase's position in the plan and the step's position in the track. The step clock starts at `step_started_at`. Phase 6 does not record a phase start in the heartbeat, so the console derives it from the recorded phase deadline and the configured time limit. The browser uses the server timestamp to advance both clocks and expire the heartbeat between polls.

Open `buildctl-ui --demo running` to cycle through the four states. The cycle spends 20 seconds in each state. Open a phase's What agents did tab to watch new rows slide in once. With reduced motion on, the pulse becomes a fixed marker and feed rows appear in place.

The heartbeat phrases live in `ui/buildctl_ui/words.py` for the terminal progress work in Phase 8. The console chapter and the bundled manual describe the new behavior.

## Verification

The UI suite passed 65 tests through `scripts/run_tests.py`. The full runner reported five failures and five errors. A clean Phase 6 checkout reproduced all ten. This environment blocks loopback binds and nested sandboxes. Its temporary files also fall inside the checkout, which affects the test for running outside a Git repository. The manual passed `docs/build.py --check`.
