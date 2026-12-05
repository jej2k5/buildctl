# Phase 29 handoff

Startup and `buildctl isolation verify` check Node tools when a phase check or generated-file command uses a Node placeholder. Node and npm are required for setup. npx is required when a command names it.

The gate records missing or hidden tools and setup launch failures as environment failures. The supervisor stops at `GATE_ENVIRONMENT_FAILURE` before it can request a fix round. This also applies when the gate runs again after a documentation pass.

## Paths checked

- Python setup. A hidden interpreter, a process launch error, or a failed virtual environment creation stops the phase. Invalid manifests and dependency install exit failures still go to a fix round.
- Node setup. Missing or hidden host tools and sandbox launch errors stop the phase. Node setup now creates the empty directory the Linux sandbox mounts as read-only Git metadata. Invalid lockfiles, npm install exit failures, and missing Prisma binaries produced by the install remain dependency failures.
- Acceptance commands and generated-file rebuilds. Both carry launch failures to the environment stop. Rebuild output mismatches still use `GENERATED_FILE_MISMATCH`.
- Temporary folder failures already stop through `AGENT_OPERATION_FAILED`. Command timeouts and ordinary command failures keep their existing handling because project code can cause them.
