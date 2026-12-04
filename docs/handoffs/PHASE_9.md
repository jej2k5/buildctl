# Phase 9 handoff

buildctl, buildctl-ui, buildctl-drafts, and buildctl-discover all read 0.3.0. `CHANGELOG.md` dates the release 2026-12-03 and opens an empty Unreleased section. The README covers 0.3.0, and the bundled manual carries the 0.3.0 stamp.

## Changes by phase

- Phase 0 added the changelog and recorded the hand-built work since 0.2.0.
- Phase 1 added pinned generated-file declarations and rebuild commands to `build.yaml`.
- Phase 2 made the gate rebuild changed generated files offline and stop when the rebuild fails or the output differs.
- Phase 3 added matching rebuild commands and digests to review coverage and evidence receipts. Reviewers get those details in place of generated file contents.
- Phase 4 added the agent activity feed to the terminal Phases tab. Press Enter on a row to read its full record.
- Phase 5 added open findings, call timing, readable files, and the docs writer's report to the terminal Phases tab.
- Phase 6 added the supervisor heartbeat to `buildctl inspect`.
- Phase 7 added live clocks, progress counts, a heartbeat pulse, and one-time activity row animations to the web console.
- Phase 8 added live clocks, progress counts, a heartbeat spinner, and one-time activity row highlights to the terminal UI.
- Phase 9 aligned the package versions, closed the release notes, and rebuilt the manual.

## Hand-built changes included in 0.3.0

Phase 0 recorded these changes. They predate the numbered phases.

- Agent evidence records agent actions and provides commit receipts that `buildctl evidence verify` checks.
- Debate mode lets the operator decide disputed findings from either UI or with `buildctl debate decide`.
- The documentation role updates docs after each phase.
- `buildctl-drafts` checks claims in release material and records demos.
- Roles load skills pinned with the plan. Claude or Codex can serve as either builder or reviewer.
- Screens, stop messages, and agent output use plain words.
- Large edits can reach a reviewer as a diff.
- Installation uses uv. The web console, terminal UI, and manual share the README banner branding.
- Fixes cover request tracking, attempt baselines, integrated phase branches, and the commit that pins the plan.
- Long notifications no longer crash the terminal UI.

## Verification

`tests/test_release_version.py` compares the four package versions with the newest dated changelog entry. The manual passed `docs/build.py --check`.

`/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` passed the release version and changelog tests, all 68 UI tests, and all 75 discovery tests. The full run exited 1 with six failures and six errors, the same totals reported in Phase 8. The failures include blocked loopback binds, blocked sandbox launches, scratch files inside the checkout, and two documentation gate tests. Run the full suite on a host with loopback access, nested sandbox support, and a writable temporary directory outside the checkout.
