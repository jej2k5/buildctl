# Changelog

This file follows Keep a Changelog, and buildctl uses Semantic Versioning.
Everything up to and including `bd57747` was built by hand, and from milestone 0.3.0 on, buildctl builds itself.

## [Unreleased]

## [0.3.0] - 2026-12-03

### Added

- The terminal Progress tab shows a heartbeat-driven spinner, elapsed clocks, and phase and step counts. The Phases tab highlights new activity rows once.
- The web console shows live step and phase clocks, progress counts, and a heartbeat-driven pulse. New activity rows slide in once.
- The supervisor writes a heartbeat during builds. `buildctl inspect` reports whether the supervisor is working, quiet, stopped responding, or absent.
- The terminal Phases tab shows what agents did. Press Enter on a feed row to read its full record. The tab also shows open findings, agent call timing, files you can open, and the docs writer's report.
- Declare generated files and their rebuild commands in `build.yaml`. Gates rebuild changed outputs offline and stop if a command fails, leaves out the output, or writes different bytes.
- The changelog records releases and their user-visible changes.
- Agent evidence records what each agent does as it works and saves a receipt for each commit that `buildctl evidence verify` checks.
- In debate mode, the builder and reviewer argue a finding. The operator decides in the console, the terminal UI, or with `buildctl debate decide`.
- The documentation role keeps the docs in sync with the code after each phase.
- `buildctl-drafts` checks every claim in release notes and posts, and records demos.
- Roles can load skills from instruction folders pinned like the plan.
- Either Claude or Codex can serve as the builder or reviewer.

### Changed

- Review coverage and evidence receipts list generated files whose rebuilds matched. Reviewers receive the rebuild command and digests in place of the generated contents.
- Screens, stop messages, and agent output use plain words.
- Edits to large existing files reach the reviewer as a diff so review can proceed.
- Install buildctl with uv.
- The console, terminal UI, and manual use the branding from the README banner.

### Fixed

- Fixed how buildctl tracks requests, chooses the baseline for an attempt, integrates phase branches, and tracks the commit that pins the plan.
- Fixed a terminal UI crash when a notification is too long.

## [0.2.0] - 2026-10-14

### Added

- buildctl runs on Linux with bubblewrap and refuses to run on hosts where it cannot prove isolation.
- `buildctl-discover` v1 drafts the roadmap. It was added on 2026-10-07.
- The buildctl manual was added on 2026-10-07.

### Changed

- The project went public under the Apache License 2.0 on 2026-10-12.

## [0.1.0] - 2026-10-06

### Added

- The first version included the supervisor, the macOS sandbox, trust pinning, and the audit log.

[0.2.0]: https://github.com/jej2k5/buildctl/tree/v0.2.0
