# Phase 8 handoff

Press 2 in `buildctl-ui tui` to see the live step track. The current step spins eight times per second while the supervisor is working and twice per second when output is quiet. A stale heartbeat stops the spinner, freezes the clocks at the last heartbeat, and points to `buildctl status`. An absent heartbeat leaves a fixed track.

The step clock uses `step_started_at`. The phase clock uses the deadline minus the configured phase time limit, as in the web console. `TEXTUAL_ANIMATIONS=none` gives the current step a fixed marker while the clocks continue. In Phases, new activity rows are highlighted for one second.

Run `buildctl-ui tui --demo running` to see the four heartbeat states. The demo spends 20 seconds in each state.

## Verification

Pilot tests cover all four heartbeat states, expiration between refreshes, elapsed clocks with animations disabled, and the one-time activity highlight. The bundled manual was regenerated and checked with `docs/build.py --check`.

`/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` passed all 68 UI tests and all 75 discover tests. The full run exited 1 with six failures and six errors across the kernel and drafts suites. The output showed blocked loopback binds, blocked sandbox launches, temporary files inside the checkout, and two documentation gate assertion failures.
