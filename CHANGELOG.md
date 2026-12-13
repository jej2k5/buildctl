# Changelog

This file follows Keep a Changelog, and buildctl uses Semantic Versioning.
Each release section says how it was made.

## [Unreleased]

## [0.5.2] - 2026-12-13

buildctl built this release in phases 55 and 56. One hand commit followed the
final sign-off: `e6dcc63` (not reviewed) corrects the page's network claims
(the AIs run with network access; only tests run offline), records the four
changed narration clips again, and switches the page to the banner's fonts.

### Added

- The manual links to five animated walks through buildctl with optional
  narration and downloadable example receipts. The web console includes
  the walks.

## [0.5.1] - 2026-12-12

buildctl built this release in phases 53 and 54 from a pinned install of
v0.5.0. One hand commit followed the final sign-off: `73c167f` (not reviewed)
fixes the banner layout, adds a Learn step to it, renders `banner.png`, and
restores the README's Why section.

### Changed

- The README and manual explain the phase loop, lessons, specialist review, spending and release checks. A test checks that the README links every manual chapter.

- The Lessons chapter explains how to list and backfill project history.

- The manual lists the ruling demo and describes debate decisions in both consoles.

## [0.5.0] - 2026-12-11

buildctl built this release in phases 35 to 52 from a pinned install of
v0.4.2. One hand commit followed the final sign-off: `c929331` (3 lines, not
reviewed) gives buildctl's history and receipt commits a fixed identity, so
merging history works on Linux hosts, and lets the Linux test job load
discover.

### Added

- Both Lessons screens show trends and retirement flags. Review suggestions to share and queue retirements from either screen.

- See which problems recur after pinning with `buildctl lessons list` or `--json`. Queue a lesson retirement with `buildctl lessons retire ID --reason TEXT`.

- Discovery includes matching lessons in roadmap interviews and lists their IDs in proposal provenance. Specialist reviews and briefs receive lessons for their role and assigned files.

- Promote project lessons with `buildctl lessons promote`. Use `buildctl lessons suggestions` to review matches from listed projects and approve or decline sharing.

- Use `buildctl lessons projects add`, `remove` and `list` to manage the projects that share lessons. Review and commit changes in the shared checkout when ready.

- Pin a shared lesson repository in `build.yaml`. Use `buildctl lessons sync` to copy matching lessons and `buildctl lessons status` to check the copy and source.

- Builders and reviewers receive matching pinned lessons. Receipts list the lessons sent or left out by the cap. Project history records lesson IDs and finding citations.

- Decide a debate with a note to queue an approved project lesson for apply. Decisions without a note create drafts for review.

- Open Lessons in the web console or terminal UI to review evidence, approve, edit or decline drafts, and apply pending lessons when the build allows it.

- Import house rules from a Markdown or text file with `buildctl lessons practice import FILE`. The approval list shows the source section and flags general engineering advice.

- Commit and pin applied lessons before running or resuming a build. A lesson-only pin refreshes a waiting checkpoint and keeps completed phases, attempts and spending.

- Review and decide lesson drafts in the terminal, write practices, and apply pending lessons to a stopped build without committing.

- Enable lesson drafting in build settings to turn repeat findings into drafts between phases or with `buildctl lessons draft`. Draft calls count toward the daily budget.

- The audit log records why lesson drafts were skipped or rejected. Run `buildctl lessons draft` to retry failed or interrupted calls.

- Lesson draft requests use history from all machines. A request needs the same problem to lead to a paid fix round in two phases.

- See each machine's project history with `buildctl lessons history`. Use `buildctl lessons backfill` to record missing phases from local state.

- buildctl saves redacted phase history on a Git reference for each machine and pushes it with receipts.

- Read project lessons and pinned shared copies with `buildctl lessons list` and `buildctl lessons show ID`. Trust initialization validates and pins the project's root `lessons/` folder.

## [0.4.2] - 2026-12-06

buildctl built phases 33 and 34 from a pinned install of v0.4.1. The release itself (version numbers, this changelog section, the rebuilt manual) was made by hand in one commit on the build branch, because milestone 0.4.2 has no release phase. There were no other hand commits on the build branch after the milestone setup merges (PRs #42 and #43).

### Added

- The web and terminal consoles show flat and agent-reported costs by phase and for the build. Use `buildctl costs --json` to read the same totals and notices as JSON.

### Fixed

- Phase commits preserve executable bits. A change to the executable bit alone appears in review and must be on an allowed path.
- buildctl stops with `REMEDIATION_NO_PROGRESS` when a fix round leaves the same gate failures. Fix the cause, then authorize an extra try from the console or CLI.

## [0.4.1] - 2026-12-05

Three fixes were made by hand on `main` before the build. Commit `4dde945` added the check for a Python the sandbox cannot run and rounded costs to cents. Commit `fd7ac1b` stopped phases when the sandbox could not start a check. buildctl built phases 29 to 32. One fix was made by hand on the build branch after phase 32: the first host run of the new release check found that its Node project could never pass, because a lockfile with no packages made buildctl report a failed install. That commit is named in the release notes.

### Added

- Run `scripts/release_check.py` on the host to test an installed release candidate on disposable Python and Node projects with stand-in agents. The check saves command output and a JSON result.
- The web console and terminal UI show the host release check at MVP sign-off. Run `buildctl release-check` to see the result in the shell.

### Fixed

- Startup and `buildctl isolation verify` report missing or hidden Node tools for checks that use Node placeholders. They also refuse to proceed when a check uses `{python}` and buildctl runs on a Python inside the home folder. The Python error names the interpreter and explains how to reinstall.
- When the sandbox cannot start a check or a setup command, the phase stops at `GATE_ENVIRONMENT_FAILURE` with the launch error before a paid fix round.
- `buildctl costs` prints dollars to the cent.
- A Node project whose lockfile pins no packages can run its checks. `npm ci` writes no `node_modules` when there is nothing to install, and buildctl treated that as a failed install.

## [0.4.0] - 2026-12-04

buildctl built this release in phases 11 to 28. Two settings-only commits were made by hand on the build branch. `6adb938` added the cost phases before the UI and benchmark work. `d65e079` supplied the cost figures to the release phase.

The operator ran `buildctl costs` on the host on 2026-12-04. For phases 11 to 27, buildctl charged $70.00 at its flat rate. The Claude reviewer reported $76.52. Codex reported 72,066,457 input tokens (70,589,824 of them cached) and 297,908 output tokens. The Codex plan bills by usage limits, with no per-call charges. Phase 28 was still running and is outside these totals.

The reported figures are what the agents said they used. They come from records kept by the 0.3.0 supervisor. Those records omit pruned attempts, and one Codex call in phase 22 reported no usage. The usage log added in phase 23 starts recording when 0.4.0 runs the build.

### Added

- Added a seeded-bug benchmark that compares generalist and specialist reviews with the Claude Code prompt cache on and off. The report uses agent-reported costs.

- The web console and terminal UI show specialist picks and briefs, review routing, carried reviews, and recorded call costs. The Stop view can approve extra phase spending.

- Specialist reviews share a prompt prefix and carry unchanged assignments forward after fixes. Receipts show which reviews ran and which carried over. `buildctl status` shows the round's estimate, usage records prompt bytes, and Claude Code reviewers can disable the prompt cache.

- Buildctl charges reported costs above the flat reservation. `limits.max_phase_cost_usd` adds an optional phase cap with a CLI spending grant. `status` and `costs` flag when recent reported costs exceed twice the flat rate.

- `buildctl costs` shows flat reservations and agent-reported dollars and tokens by phase. New phase receipts include reported usage.

- Buildctl validates and pins specialist rosters and briefs. `inspect` and `validate` show the specialists picked for each phase.

- Buildctl records planned specialist assignments in review receipts, checks that every changed file has an assignment, and gives the reviewer a change outline.
- Buildctl runs picked specialist reviews in parallel. It reserves the cost of the whole review round up front and records each call in the receipt.

- One combining review gives the phase verdict after the specialist reviews. The receipt records its cost and shows which findings it merged.
- Picked specialists can brief the implementer from a read-only workspace. Buildctl reserves their costs up front and records each brief and any cut in the phase receipt.
- Discovery proposes specialist rosters, phase picks, and briefs for new and pinned roadmaps. The draft roadmap shows the estimated extra cost per phase. Finalize shows the diff against the pin.
- Discovery checks specialist picks and rejects unused roster entries. Roadmap review flags briefs that loosen rules and missing security picks on phases that touch trust boundaries.

### Fixed

- Sandboxed build roles and gate commands get private temporary folders outside the workspace. buildctl removes each folder when the command finishes.
- Both UIs isolate CLI actions from the launch folder and warn when the UI loads buildctl from the governed repository.
- The phase secret scan checks added and changed lines, so unchanged credential-like text in an edited file no longer stops the phase.
- The terminal UI can open or close while a refresh is in progress without crashing on missing widgets.

## [0.3.0] - 2026-12-03

buildctl built the changelog, generated-file support (declarations, gate rebuilds, and reviewer reports), and terminal phase detail in phases 0 to 10 of milestone 0.3.0. It also built the supervisor heartbeat, live progress in both UIs, and the phase 10 fixes.

Pull requests #1 to #30 were built by hand before the milestone and merged into `main` through `bd57747`. They added agent evidence, debate mode and the Decide button, the documentation role, buildctl-drafts and recorded demos, skills, and support for either CLI in either role. They also added plain words, large-file diffs for review, uv installation, the banner branding, and the fixes marked below.

Four settings-only commits were made by hand on the build branch during the milestone. `eaac75d` raised buildctl's own review limit to 250 KB. `716d847` kept test runner temporary files out of the workspace. `78dbacb` steered phase prompts away from files holding fake secrets. `8f87946` added phase 10.

### Added

- The terminal Progress tab shows a heartbeat-driven spinner, elapsed clocks, and phase and step counts. The Phases tab highlights new activity rows once.
- The web console shows live step and phase clocks, progress counts, and a heartbeat-driven pulse. New activity rows slide in once.
- The supervisor writes a heartbeat during builds. `buildctl inspect` reports whether the supervisor is working, quiet, stopped responding, or absent.
- The terminal Phases tab shows what agents did. Press Enter on a feed row to read its full record. The tab also shows open findings, agent call timing, files you can open, and the docs writer's report.
- Declare generated files and their rebuild commands in `build.yaml`. Gates rebuild changed outputs offline and stop if a command fails, leaves out the output, or writes different bytes.
- The changelog records releases and their user-visible changes.
- Agent evidence records what each agent does as it works and saves a receipt for each commit that `buildctl evidence verify` checks. (built by hand)
- In debate mode, the builder and reviewer argue a finding. The operator decides in the console, the terminal UI, or with `buildctl debate decide`. (built by hand)
- The documentation role keeps the docs in sync with the code after each phase. (built by hand)
- `buildctl-drafts` checks every claim in release notes and posts, and records demos. (built by hand)
- Roles can load skills from instruction folders pinned like the plan. (built by hand)
- Either Claude or Codex can serve as the builder or reviewer. (built by hand)

### Changed

- Review coverage and evidence receipts list generated files whose rebuilds matched. Reviewers receive the rebuild command and digests in place of the generated contents.
- Screens, stop messages, and agent output use plain words. (built by hand)
- Edits to large existing files reach the reviewer as a diff so review can proceed. (built by hand)
- Install buildctl with uv. (built by hand)
- The console, terminal UI, and manual use the branding from the README banner. (built by hand)

### Fixed

- Fixed a terminal UI crash when a phase row is highlighted while the tabs are absent.
- Fixed how buildctl tracks requests, chooses the baseline for an attempt, integrates phase branches, and tracks the commit that pins the plan. (built by hand)
- Fixed a terminal UI crash when a notification is too long. (built by hand)

## [0.2.0] - 2026-10-14

This release was built by hand.

### Added

- buildctl runs on Linux with bubblewrap and refuses to run on hosts where it cannot prove isolation.
- `buildctl-discover` v1 drafts the roadmap. It was added on 2026-10-07.
- The buildctl manual was added on 2026-10-07.

### Changed

- The project went public under the Apache License 2.0 on 2026-10-12.

## [0.1.0] - 2026-10-06

This release was built by hand.

### Added

- The first version included the supervisor, the macOS sandbox, trust pinning, and the audit log.

[Unreleased]: https://github.com/jej2k5/buildctl/compare/v0.5.2...HEAD
[0.5.2]: https://github.com/jej2k5/buildctl/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/jej2k5/buildctl/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/jej2k5/buildctl/compare/v0.4.2...v0.5.0
[0.4.2]: https://github.com/jej2k5/buildctl/tree/v0.4.2
[0.4.1]: https://github.com/jej2k5/buildctl/tree/v0.4.1
[0.4.0]: https://github.com/jej2k5/buildctl/tree/v0.4.0
[0.3.0]: https://github.com/jej2k5/buildctl/tree/v0.3.0
[0.2.0]: https://github.com/jej2k5/buildctl/tree/v0.2.0
[0.1.0]: https://github.com/jej2k5/buildctl/tree/ee1468d85ae3209c1f80292d62625df368284a40
