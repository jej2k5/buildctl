# Phase 28 handoff

buildctl built this release in phases 11 to 28. Two settings-only commits were made by hand on the build branch. `6adb938` added the cost phases before the UI and benchmark work. `d65e079` supplied the cost figures to the release phase.

The operator ran `buildctl costs` on the host on 2026-12-04. For phases 11 to 27, buildctl charged $70.00 at its flat rate. The Claude reviewer reported $76.52. Codex reported 72,066,457 input tokens (70,589,824 of them cached) and 297,908 output tokens. The Codex plan bills by usage limits, with no per-call charges. Phase 28 was still running and is outside these totals.

The reported figures are what the agents said they used. They come from records kept by the 0.3.0 supervisor. Those records omit pruned attempts, and one Codex call in phase 22 reported no usage. The usage log added in phase 23 starts recording when 0.4.0 runs the build.

## User-visible changes

- Phase 11 fixed terminal UI crashes during startup and shutdown.
- Phase 12 limited the phase secret scan to added and changed lines.
- Phase 13 isolated CLI actions in both UIs from the launch folder and added a warning when the UI loads buildctl from the governed repository.
- Phase 14 gave sandboxed roles and gate commands private temporary folders outside the workspace.
- Phase 15 added pinned specialist rosters and briefs. `inspect` and `validate` show phase picks.
- Phase 16 added file assignments, review coverage checks, and a change outline for the reviewer.
- Phase 17 added parallel specialist reviews, a reservation for the round, and a receipt for each call.
- Phase 18 added one combining review for the phase verdict. The receipt shows which findings it merged and its cost.
- Phase 19 added read-only specialist briefs for the implementer, with reservations and receipt entries for briefs and cuts.
- Phase 20 added discovery proposals for rosters, picks, and briefs, plus estimated extra spending per phase.
- Phase 21 added validation for specialist picks and unused roster entries. Roadmap review checks for briefs that loosen rules and missing security picks on phases that touch trust boundaries.
- Phase 22 let discovery amend pinned roadmaps with specialists and show the diff at finalize.
- Phase 23 added agent-reported dollars and tokens to `buildctl costs` and new phase receipts.
- Phase 24 added charges above the flat reservation, optional phase caps, spending grants, and alerts for recent reported costs above twice the flat rate.
- Phase 25 shared prompt prefixes and carried unchanged specialist assignments forward after fixes. Receipts show which reviews ran or carried over. Status shows the round estimate, usage records prompt bytes, and Claude Code reviewers can disable the prompt cache.
- Phase 26 showed specialist picks, briefs, routing, carried reviews, and recorded call costs in both UIs. The Stop view can approve extra phase spending.
- Phase 27 added a seeded-bug benchmark for generalist and specialist reviews with the Claude Code prompt cache on and off.
- Phase 28 set the package versions to 0.4.0, dated the release notes, and rebuilt the manual.

## Verification

The version-agreement and changelog tests passed. The generated manual matched its rebuild.

In gate mode, all 80 UI tests and 91 discovery tests passed. The drafts suite passed with two recorder tests skipped. The two documentation link tests recorded in the phase 26 handoff still failed. Their temporary files landed under `.factory-runtime`, which the link checker skips.
