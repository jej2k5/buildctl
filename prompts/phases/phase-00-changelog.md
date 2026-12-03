# Phase 0: Changelog

buildctl has no `CHANGELOG.md` and no release tags. Milestone 0.3.0 is the first release buildctl builds itself (see `docs/planning/self-hosted-launch.md`), and its release notes need a changelog to cite. This phase is also the build's shakedown: small on purpose, so the implement, gate, review and commit steps are proven before the real work.

## Write

`CHANGELOG.md` at the repository root, in the Keep a Changelog shape:

- A one-line intro saying the file follows Keep a Changelog and the project uses semantic versioning.
- `## [Unreleased]`, with one line under `### Added`: "Changelog." (Later phases add their own lines here.)
- `## [0.2.0] - 2026-10-14`: what 0.2.0 shipped, from the repository's own history (`git log`, `README.md`, `docs/planning/linux-isolation.md`). The headline is the Linux isolation backend on bubblewrap. Keep it to the facts the history shows.
- `## [0.1.0]`: one line, the first public release. Use the date of the commit that added the Apache 2.0 license (`git log --diff-filter=A -- LICENSE`).

Plain words, no em dashes, no marketing. Every line must be true of the history.

## Tests

`tests/test_changelog.py`, standard library `unittest`:
- The file exists and starts with `# Changelog`.
- Version headings are `## [Unreleased]` first, then `## [X.Y.Z] - YYYY-MM-DD` in descending version order (0.1.0 may omit the date only if the history can't give one; prefer a date).
- Under each version, only the Keep a Changelog section names appear (Added, Changed, Deprecated, Removed, Fixed, Security).
- No em dash anywhere in the file.

Every existing test still passes (`python scripts/run_tests.py`).

Write the handoff at `docs/handoffs/PHASE_0.md`: what you wrote, where each 0.2.0 line came from, and anything you left out.
