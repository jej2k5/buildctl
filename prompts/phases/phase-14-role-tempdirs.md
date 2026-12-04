# Phase 14: A writable temp folder for every sandboxed role

`sanitized_environment` in `buildctl/supervisor/isolation.py` sets `TMPDIR` only when a role is given a home. During 0.3.0 the implementer's test run found no usable temp folder, Python's `tempfile` fell back to the current folder, and a test left `buildctl-demo-*` folders in the phase workspace; buildctl rightly stopped the phase for an unattributed path. The test runner now works around it (`keep_temporary_files_out` in `scripts/run_tests.py`); the kernel should make the workaround unnecessary.

## Do

- Every role buildctl runs in a sandbox (implementer, reviewer, documenter, debate turns, gate) gets a private, writable temp folder outside the workspace and outside the repo, created before the role starts and removed after.
- Set `TMPDIR`, `TMP` and `TEMP` to it. The macOS sandbox profile and the bubblewrap setup must both allow writes there and nowhere new besides.
- If the folder can't be created or written, the role doesn't start: stop with a plain-words message naming the folder. Never fall back to the workspace.
- Leave `scripts/run_tests.py` as it is; it still protects runs outside buildctl.
- Document the folder in the manual's isolation chapter.

## Tests

- For each role, inside its sandbox, `tempfile.gettempdir()` is writable and not inside the workspace or repo. Mark tests that need to start a real sandbox so they skip inside the gate (`BUILDCTL_TESTS_IN_GATE=1`), as the existing nested-sandbox tests do, and also test the environment and profile construction directly so the gate still covers the logic.
- An unwritable temp folder stops the role before it starts.
- The folder is gone after the role finishes, including when it fails.

Write the handoff at `docs/handoffs/PHASE_14.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
