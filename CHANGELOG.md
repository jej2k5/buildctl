# Changelog

This file follows Keep a Changelog, and buildctl uses Semantic Versioning.
Everything up to and including `bd57747` was built by hand, and from milestone 0.3.0 on, buildctl builds itself.

## [Unreleased]

### Added

- The terminal Progress tab shows a heartbeat-driven spinner, elapsed clocks, and phase and step counts. New activity rows are highlighted once.

- The web console shows live step and phase clocks, progress counts, and a heartbeat-driven pulse. New activity rows slide in once.
- The supervisor writes a heartbeat during builds. `buildctl inspect` reports whether the supervisor is working, quiet, stopped responding, or absent.

- The terminal Phases tab shows open findings, agent call timing, readable files, and the docs writer's report.
- The terminal Phases tab shows what agents did. Press Enter on a feed row to read its full record.
- Gates rebuild changed generated files offline and stop if the output differs or the command fails to write it.
- `build.yaml` accepts and validates a pinned list of generated files and their commands.
- Changelog.
- Agent evidence records what each agent does as it works and saves a receipt for each commit that `buildctl evidence verify` checks.
- In debate mode, the builder and reviewer argue a finding. The operator decides in the console, the terminal UI, or with `buildctl debate decide`.
- The documentation role keeps the docs in sync with the code after each phase.
- `buildctl-drafts` checks every claim in release notes and posts, and records demos.
- Roles can load skills from instruction folders pinned like the plan.
- Either Claude or Codex can serve as the builder or reviewer.

### Changed

- Review coverage and evidence receipts record which generated files rebuilt and matched. Review prompts omit their contents.

- Screens, stop messages, and agent output use plain words.
- Edits to large existing files reach the reviewer as a diff so review can proceed.
- Install buildctl with uv.
- The console, terminal UI, and manual use the branding from the README banner.

### Fixed

- Fixed request bookkeeping, the attempt baseline, the integrated phase branch, and governance SHA handling.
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
