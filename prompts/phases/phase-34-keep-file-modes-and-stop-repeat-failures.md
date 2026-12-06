# Phase 34: Keep file modes, and stop fix rounds that repeat the same failure

Found on 2026-12-06 in the Yapkie build. Phase 12 wrote `scripts/deploy.sh` and made it executable. Its gate passed in the workspace. buildctl then committed the file without the executable bit, because the commit copies file bytes only (`shutil.copyfile` in `apply_and_commit`). Phase 13's gate ran phase 12's own test, which runs the script, and got `PermissionError`. The script was outside phase 13's allowed paths, so phase 13 could not fix it. buildctl still paid for four fix rounds, and all five gate results were byte-identical. JJ fixed the mode by hand (Yapkie commit `8d42694`).

Two bugs:
1. The committed tree can differ from the tree that passed the gate and the review. A file's executable bit is lost, and a change to the bit alone is invisible: the workspace manifest hashes bytes only.
2. Fix rounds keep running when a round changes nothing about the failure.

## Do

**File modes**
- The workspace manifest records whether each regular file is executable, alongside its content digest. A change to the executable bit alone is a change: it shows up in the delta, the delta digest, and the review evidence ("mode 100644 → 100755"). It has to pass allowed paths like any other change.
- `apply_and_commit` gives each committed file the executable bit it had in the workspace (git modes 100644 and 100755 only; no other permission bits). After staging, check that the staged modes match the delta, as the staged paths already are, and stop with the existing safety error if they differ.
- The baseline check against the base commit compares the mode as well as the content.
- Symlinks stay refused as today.

**Repeat failures**
- When a fix round's gate fails with the same failures as the gate before it, stop before paying for another fix round. Use a new stop code `REMEDIATION_NO_PROGRESS` (signal danger). "Same" means the same failing gates with the same output, compared after removing what changes run to run (temporary directory paths, timings). Byte-identical results always count as the same.
- The stop detail says in plain words that the last fix round did not change the failure, and names the failing commands. Where the output names files outside the phase's allowed paths (for example a traceback through a test file the phase may not edit), list those files and say the phase may not be able to fix them.
- The remedy matches `REMEDIATION_ATTEMPTS_EXHAUSTED`: fix the cause, then `buildctl retry --authorize-extra-attempt`. The extra-attempt grant accepts this code too.
- Add the code to the stops chapter of the manual, the console's stop wording, and the levers that offer an extra try.

## Tests

Modes: a phase that creates an executable script commits it as 100755; a phase that only runs `chmod +x` on an existing file produces a one-path delta, shows the mode change in review evidence and commits it; a mode change outside allowed paths fails as an unattributed path; a non-executable file stays 100644; staged modes that differ from the delta raise the safety error. Repeat failures: two identical failing gates in a row stop with `REMEDIATION_NO_PROGRESS` after one fix round; results that differ only in temporary paths count as the same; a fix round that changes the failure keeps going until the existing limit; the detail names a failing file outside allowed paths; an extra-attempt grant clears the stop.

Write the handoff at `docs/handoffs/PHASE_34.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
