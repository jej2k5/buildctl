# Phase 13 handoff

The web console and terminal UI launch `buildctl`, `buildctl-drafts` and `buildctl-discover` with Python's `-I` flag and a working folder outside the governed repository. The launcher uses the exact `buildctl` file imported by the UI. It resolves optional packages through the UI's interpreter, including user-site and editable installs.

The CLI gets an explicit environment that keeps the selected state directory, required settings and configured role credentials. Both UIs warn when the imported kernel lives inside the governed repository. Start the installed UI from another folder and pass `--repo <path>` to open the same build.

The console chapter and changelog describe the change. The generated manual was rebuilt.

## Verification

`/Users/Shared/buildctl-gate/bin/python docs/build.py --check`, `node --check ui/buildctl_ui/web/app.js` and `git diff --check` passed.

The first full test run hit workspace restrictions on nested sandboxes, loopback binds and temporary directories outside the checkout.

The rerun of `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` with `BUILDCTL_GATE_PROCESS=1` passed all 75 UI tests, including the four new tests. Discover passed all 75 tests. Drafts passed 30 tests and skipped two that need loopback. The command exited 1 after two documentation link-gate problems and one repository-resolution failure in the kernel suite. The repository test's temporary directory was inside this checkout.
