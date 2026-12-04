# Phase 10 handoff

`phase_highlighted` and `refresh_phase_detail` now return when the screen or tabs are absent. The refresh also returns if the phase table is absent. The file and activity selection handlers use the table carried by the event. The progress and highlight timers use references to their widgets.

`CHANGELOG.md` records how 0.3.0 was made, names the four hand commits, and marks the hand-built list entries. All release headings have link definitions. The 0.1.0 link points to the last commit dated 2026-10-06 because the checkout has no 0.1.0 tag.

`test_tui_lifecycle.py` calls the phase callbacks before a screen exists and on a mounted screen with no tabs. `test_changelog_provenance.py` checks the four commit IDs and the heading link definitions.

## Test results

The runs used `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py`.

| Run | Exit | Kernel | UI | Drafts | Discover |
| --- | --- | --- | --- | --- | --- |
| 1 | 1 | 6 failures, 4 errors | 1 lifecycle error | 2 errors | 75 passed |
| 2 | 1 | 6 failures, 4 errors | 69 passed | 2 errors | 75 passed |
| 3 | 1 | 6 failures, 4 errors | 69 passed | 2 errors | 75 passed |
| 4 | 1 | 6 failures, 4 errors | 69 passed | 2 errors | 75 passed |

Run 1 exposed `ScreenStackError` before Textual creates its first screen. Runs 2 through 4 exercised the added screen guard and passed all UI tests three times in a row. The activity-highlight, changelog, and version-agreement tests passed in all four runs.

All runs hit two documentation gate failures and sandbox permission failures. The repository-resolution test failed because its scratch directory was inside the checkout. The two draft recording tests could not bind to `127.0.0.1`. Full-suite verification needs a host that allows nested sandbox launches and loopback binds and provides a writable temporary directory outside the checkout.
