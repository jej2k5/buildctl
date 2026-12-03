# Phase 0: Changelog

buildctl has no `CHANGELOG.md` and no release tags. Milestone 0.3.0 is the first release buildctl builds itself (see `docs/planning/self-hosted-launch.md`), and its release notes need a changelog to cite. This phase is also the build's shakedown: small on purpose, so the implement, gate, review and commit steps are proven before the real work.

## Write

`CHANGELOG.md` at the repository root, in the Keep a Changelog shape. The facts below come from the repository's history (checked by the operator on 2026-12-03); use them, and don't add claims they don't support. The reviewer can't run `git`, so every version line must be checkable against this prompt, `README.md` or the files in `docs/`.

- **Intro:** the file follows Keep a Changelog and the project uses semantic versioning. Add one sentence: everything up to `bd57747` was built by hand; from milestone 0.3.0 on, buildctl builds itself.
- **`## [Unreleased]`:** `### Added` with "Changelog." first, then the work merged by hand since 0.2.0, grouped under Added, Changed and Fixed, one line each, in plain words:
  - Agent evidence: a live record of what each agent did and a per-commit receipt checked by `buildctl evidence verify` (PRs #1 to #3, 2026-11-03).
  - Debate mode: the builder and reviewer argue a finding, and the operator decides in the console, the terminal UI or `buildctl debate decide` (PR #4, 2026-11-03; Decide for interactive debates, PR #25, 2026-12-02).
  - The documentation role, which keeps docs true to the code phase by phase (PR #12, 2026-11-25).
  - `buildctl-drafts`: release notes and posts with every claim checked, and recorded demos (PRs #13 to #15, 2026-11-26).
  - Skills: instruction folders a role can load, pinned like the plan (PR #17, 2026-11-27).
  - Either CLI can fill either role, Claude or Codex (PR #22, 2026-12-01).
  - Changed: plain words on every screen, in stop messages and in what agents write (PR #18, 2026-11-28); edits to large existing files reach the reviewer as a diff instead of stopping (PR #12); install with uv (PR #26, 2026-12-02); the console, terminal UI and manual carry the banner's branding (PR #29, 2026-12-03).
  - Fixed: the request bookkeeping, attempt baseline, integrated phase branch and governance SHA fixes (PRs #5 to #9, 2026-11-04), and the terminal UI crash on a long toast (PR #24, 2026-12-01).
- **`## [0.2.0] - 2026-10-14`:** buildctl runs on Linux, with an isolation backend on bubblewrap, refusing hosts where it can't prove isolation (`docs/planning/linux-isolation.md`). Also new since 0.1.0: buildctl-discover v1, which drafts the roadmap (2026-10-07), and the manual (2026-10-07). Tag `v0.2.0`.
- **`## [0.1.0] - 2026-10-06`:** the first version: the supervisor, the macOS sandbox, trust pinning and the audit log. Under 0.2.0's Changed, note that the project went public under the Apache 2.0 license on 2026-10-12.

Plain words, no em dashes, no marketing.

## Tests

`tests/test_changelog.py`, standard library `unittest`:
- The file exists and starts with `# Changelog`.
- Version headings are `## [Unreleased]` first, then `## [X.Y.Z] - YYYY-MM-DD` in descending version order (0.1.0 may omit the date only if the history can't give one; prefer a date).
- Under each version, only the Keep a Changelog section names appear (Added, Changed, Deprecated, Removed, Fixed, Security).
- No em dash anywhere in the file.

Every existing test still passes (`python scripts/run_tests.py`).

Write the handoff at `docs/handoffs/PHASE_0.md`: what you wrote, where each 0.2.0 line came from, and anything you left out.
