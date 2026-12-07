# Phase 34 handoff

The workspace manifest and delta record each file's executable bit with its content digest. Review shows mode changes such as `mode 100644 → 100755`. A mode-only edit must be on an allowed path. buildctl checks the staged modes and content against the reviewed delta before committing. Declared generated files must also match the mode produced by their rebuild.

If a fix round leaves the same failing checks and output, buildctl stops at `REMEDIATION_NO_PROGRESS` before another paid round. The comparison ignores temporary directory names and common timing output. Read the failing commands and any files outside the phase's allowed paths in the stop detail. Fix the cause, then run `buildctl retry --authorize-extra-attempt --nonce <n>` with the nonce from `buildctl status`. The retry starts a fresh try.

Regression tests cover mode-only changes, executable and regular commits, staged mode mismatches, repeated gate failures, and retry authorization. Run them with `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py`.
