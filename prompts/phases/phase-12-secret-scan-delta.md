# Phase 12: The secret scan reads only what a phase added

`attributed_delta` in `buildctl/supervisor/git.py` reads the first 10,000 characters of every changed file and stops the phase (`secret-like content in phase path`) if `matches_secret_pattern` finds anything. So a phase that adds one harmless line to a file that already held fake secrets (buildctl's own secret tests) stops, though it added nothing secret. 0.3.0 phase 3 hit this on `tests/test_evidence.py`.

## Do

- Scan only the text the phase added or changed: for an existing file, the lines in the new version that aren't in the phase's base version; for a new file, all of it. Compare against the base in the workspace's Git history, not against anything an agent can write.
- Keep the limit on how much is scanned, but apply it to the added text, so a large file can't hide a secret past the first 10,000 characters of the file.
- A secret the phase adds is still caught, whether it's on a new line, spliced into an existing line, or split across two added lines.
- Don't change `matches_secret_pattern` or `buildctl/supervisor/safety.py`. The change belongs in `git.py` or a new module beside it.
- Say in the manual's reference (the stop's entry) that the scan reads what the phase added.

## Tests

In a new test file. Build every secret-shaped value at run time from pieces (for example `"sk" + "-" + "A1b2C3d4" * 6`), never as a literal.
- A file with an existing secret-shaped line, plus a harmless added line: the delta passes.
- The same file with a secret-shaped value added on a new line, spliced into an existing line, or split across two added lines: the phase stops.
- A new file with a secret-shaped value past the 10,000th character of the file but within the added text: the phase stops.
- A deleted file never trips the scan.

Write the handoff at `docs/handoffs/PHASE_12.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
