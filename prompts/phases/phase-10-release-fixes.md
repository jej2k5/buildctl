# Phase 10: Fix the terminal UI startup crash and correct the release notes

Phase 9 cut 0.3.0. The operator's check afterwards found two problems. Fix both. No new features, and the version stays 0.3.0.

## 1. The terminal UI can crash while it starts or closes

`phase_highlighted` in `ui/buildctl_ui/tui.py` (added in phase 5) calls `self.query_one(TabbedContent)`. A `DataTable.RowHighlighted` event can arrive when the tabs aren't mounted (while the app starts or shuts down), and `query_one` then raises `NoMatches` and the app dies. `uitests.test_tui_live_progress.LiveTerminalProgress.test_new_activity_row_highlights_once` hits it intermittently: it failed 2 runs out of 7 on the operator's Mac.

- Make the handler do nothing when the tabs aren't there, instead of raising. Check the other handlers phases 4 to 8 added to `tui.py` for the same pattern (a `query_one` in an event handler or timer that can run before mount or after unmount) and fix each one the same way.
- Add a test that fails deterministically without the fix: deliver a row-highlight (or call the handler) when no `TabbedContent` is mounted, and assert nothing raises.
- `test_new_activity_row_highlights_once` must pass every time. Run `python scripts/run_tests.py` three times in a row and report each result in the handoff.

## 2. The changelog overclaims

`CHANGELOG.md` says that from milestone 0.3.0 on, buildctl builds itself, and the 0.3.0 section lists work built by hand as if the build made it. Make it accurate:

- Under `## [0.3.0]`, add a short note before the lists saying how this release was made:
  - Built by buildctl, in phases 0 to 10 of milestone 0.3.0: the changelog, generated files (declare, rebuild at the gate, show the reviewer), the terminal phase detail, the supervisor heartbeat and live progress in both UIs, and this phase's fixes.
  - Built by hand before the milestone (pull requests #1 to #30, merged into `main` up to `bd57747`): agent evidence, debate mode and the Decide button, the documentation role, buildctl-drafts and recorded demos, skills, either CLI in either role, plain-words copy, large-file diffs for review, uv install, the banner branding, and the fixes listed under Fixed.
  - Four settings-only commits were made by hand on the build branch during the milestone, outside buildctl: `eaac75d` (buildctl's own review limit raised to 250 KB), `716d847` (test runner keeps temporary files out of the workspace), `78dbacb` (phase prompts steer away from files holding fake secrets), and the commit that added this phase (find it with `git log`; its subject starts "Add phase 10"). Name all four by short hash.
- In each list, mark the hand-built lines with "(built by hand)" at the end, so a reader can tell which is which. Don't change what any line says otherwise.
- Change the file's opening lines so they no longer claim everything from 0.3.0 on is built by buildctl; say instead that each release section says how it was made.
- Add the missing link definitions at the bottom: `[Unreleased]` comparing `v0.3.0...HEAD`, and `[0.3.0]` pointing at `https://github.com/jej2k5/buildctl/tree/v0.3.0`, next to the existing `[0.2.0]` one.
- Keep `tests/test_changelog.py` and the version-agreement test passing. Add a test that the 0.3.0 section names the four hand commits and that every link reference used in a heading has a definition.

## Don't

- Don't change the version, the manual, or any other file. The release notes text in the manual isn't part of this phase.

Write the handoff at `docs/handoffs/PHASE_10.md`.

**Tests (operator note, 2026-12-03):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note, 2026-12-03):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and buildctl's secret scan stops any phase that changes them. Put new tests in a new test file.
