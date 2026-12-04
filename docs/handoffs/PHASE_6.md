# Phase 6 handoff

The supervisor writes `heartbeat.json` beside `state.json` when a run starts, when the step changes, and every five seconds during the run. It replaces the file atomically. It stops the writer and removes the file before releasing the build lock on a clean exit. A killed process leaves its last heartbeat behind.

Both UIs can use the `heartbeat` field from `buildctl inspect`. Its `status` is `working`, `quiet`, `stopped_responding`, or `absent`. A valid heartbeat includes `step_started_at` in UTC. Fresh heartbeats include `last_activity_at`, which comes from recorded agent output or captured gate output during the step. It defaults to the step start.

The heartbeat has no effect on canonical state, audit entries, or digests. The running and watching chapter documents the file and its four states. No UI behavior changed in this phase.

`tests/test_heartbeat.py` covers all four states, recorded output, gate capture, refresh during a blocked run, cleanup on exit, a killed supervisor, and byte-for-byte stability of state and audit files during refresh.

`/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` passed all five heartbeat tests, all 62 UI tests, and all 75 discovery tests. The same ten kernel and two drafts tests failed on the unchanged checkout. This environment blocks loopback sockets and nested macOS sandboxes. The writable temporary folder is inside the checkout. Run the full suite on a host with loopback access, sandbox support, and a writable temporary folder outside the checkout.

`/Users/Shared/buildctl-gate/bin/python -B docs/build.py --check` and `git diff --check` passed.
