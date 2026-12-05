# Phase 31: Show the release check at sign-off

Spec: `docs/planning/release-check.md`, section "Part 3: the sign-off shows it". Decided by JJ on 2026-12-05: a missing or failed check warns and never blocks.

## Do

- A read-only kernel command, `buildctl release-check`, reads `release-check.json` from the control folder (written by `scripts/release_check.py --project`, phase 30) and prints, in plain words, whether a check has passed for the commit at the head of the build branch. The four answers: passed for this commit; failed (name the step); ran for a different commit; none. A file that doesn't parse or is missing fields counts as none, said plainly. It never blocks anything.
- At the `mvp_completion` checkpoint, the web console and the terminal UI show that answer next to the sign-off. Passed: clear signal. Failed, stale or none: caution signal with the plain words, such as "No release check for this commit". The approve button works the same in every case. Both UIs read it only by running the CLI.
- The release-check result is not audited state. Don't add it to `state.json`, the receipts or the audit log.
- Manual: the sign-off section says what the line means and how to run the check.

## Tests

Each of the four answers from the command, including a malformed file; both UIs show the right signal and words for each; sign-off approval still works with no check, a failed check and a stale one; the UIs never read the file directly.

Write the handoff at `docs/handoffs/PHASE_31.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
