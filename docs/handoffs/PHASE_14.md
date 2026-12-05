# Phase 14 handoff

Agent calls, debate turns, dependency provisioning and gate commands get separate temporary folders. The supervisor checks each folder for writes before launch and removes it when the call ends. Both sandboxes allow writes to the exact folder. `TMPDIR`, `TMP` and `TEMP` name the same path.

The supervisor uses the first set host temp variable, in that order, or `/tmp` when none is set. If the location is protected or unwritable, the role stops before launch.

`tests/test_role_temp.py` checks temp setup, refusal, cleanup and both sandbox command builders. It also runs each role with the host's production sandbox when the test runner is outside the gate.
