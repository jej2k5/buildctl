# Phase 12 handoff

The secret scan compares changed files with the phase's pinned commit. It reads the old bytes from the supervisor's Git repository and checks them against the saved baseline.

The scan checks new and replaced lines in existing files. It checks all lines in new files and skips deleted file contents. It uses overlapping 10,000-character windows and checks joins between adjacent added lines for split values.

`tests/test_phase_secret_scan.py` covers harmless edits to a file with an existing credential-shaped line, staged additions, edits within a line, values split across lines, new files with values past character 10,000, and deletions.

The manual's stop entry and the changelog describe the new scan.

## Verification

`/Users/Shared/buildctl-gate/bin/python docs/build.py --check` and `git diff --check` passed.

The six new tests passed in `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py`. The kernel suite reported 6 failures and 4 errors, the same counts as Phase 11. The failures and errors came from documentation gates, repository resolution with temporary files inside the checkout, sandbox launches, and loopback binds.

The UI suite passed 71 tests. The discover suite passed 75 tests. Two drafts tests could not bind to loopback. The full command exited 1.
