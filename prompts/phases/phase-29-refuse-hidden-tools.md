# Phase 29: Refuse tools the sandbox can't run, before any paid call

Spec: `docs/planning/release-check.md`, section "Part 1: no paid fix rounds for machine problems".

0.4.1 already refuses at start, and in `buildctl isolation verify`, when buildctl's own Python sits inside the home folder and a check uses `{python}` (`hidden_python_problem` in `buildctl/supervisor/gates.py`, called from `Supervisor.bootstrap` and `Supervisor.verify_isolation`). A check the sandbox couldn't start already stops at `GATE_ENVIRONMENT_FAILURE`. Node was missed. `node_executables()` refuses Node, npm or npx inside the home folder or missing from PATH, but only during the gate, as a `ProvisioningError`. The gate records that as a failed dependency step, and the phase pays for fix rounds that can't help. Close that gap, and any other one like it.

## Do

- At start and in `buildctl isolation verify`, refuse when any phase's check, or any declared generated file's command, uses `{node}`, `{npm}` or `{npx}` and that tool is missing from PATH or lives inside the home folder. Same place and same shape as the Python refusal: one plain message naming the tool, its path and the fix. A project with no Node checks is never refused for Node.
- Split machine problems from code problems during provisioning. A provisioning failure caused by the machine (a hidden or missing interpreter or tool) is marked as an environment failure in the gate result and stops the phase at `GATE_ENVIRONMENT_FAILURE`, with no fix round. A failure the agent can cause (a bad `pyproject.toml`, a lockfile that doesn't resolve, an install error from the manifest) still goes to a fix round as today. Keep the split in one place, so a new tool can't forget it.
- Look for other spots where a machine problem reaches the implementer as a failing test, and handle them the same way. List what you checked in the handoff, including any you left alone and why.
- Update the `GATE_ENVIRONMENT_FAILURE` section of the manual to say it also covers tools the setup step couldn't find or run.

## Tests

Node under the home folder, or missing, refuses at start and in isolation verify when a check uses a Node placeholder, and doesn't when none does. A hidden Node at gate time stops at `GATE_ENVIRONMENT_FAILURE` with no remediation call. A bad manifest or lockfile still gets a fix round. The existing Python refusal and launch-failure tests still pass.

Write the handoff at `docs/handoffs/PHASE_29.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
