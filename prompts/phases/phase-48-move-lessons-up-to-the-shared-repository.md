# Phase 48: Move lessons up to the shared repository

## Objective

The operator can move any project lesson up to the shared repository by hand, and buildctl suggests moving one up when the same problem shows up in a second listed project.

`buildctl lessons promote ID` writes a project lesson into a shared checkout, uncommitted, with its evidence and an id made from a short project name and the lesson's own number (for example `S-mcpxy-12`), so two projects promoting at once never pick the same id.

For suggestions, read each listed project's history: fetch only its `refs/buildctl/history/*` references on the host, with the safe fetch helper from the backfill phase into a bare cache, with the operator's normal git access, into a cache in buildctl's state folder; a local clone path also works. Never check out or run anything from it. Check every name and path in fetched entries with the safe-path helpers before using it. Match with the repeat-finding phase's rule. A suggestion carries evidence from both projects and appears in the Lessons view with approve and decline. Approving a suggestion runs promote into the same checkout, with a nonce check like other operator decisions. Declined suggestions are remembered. Nothing is pushed by buildctl. Tests use local repositories only.

Add `buildctl lessons suggestions --json` with each suggestion's evidence and nonce, and `buildctl lessons suggestions decide ID approve|decline --nonce N [--checkout PATH]`. Declined suggestions go in the same declined store the repeat-finding phase built, keyed by kind (draft or suggestion) and group. The screens show suggestions in a later phase.

**Tests this phase must add** (in `tests/test_lesson_promotion.py`): promote writes the lesson with the next id and evidence, uncommitted; the same problem in a second listed project makes a suggestion with evidence from both; a declined suggestion is not offered again; only the history reference is fetched; an unsafe path in a fetched entry is refused; nothing is pushed; a listed address with a disallowed transport is refused before git runs; approving a suggestion promotes it and a stale nonce is refused; suggestions print valid JSON with nonces.

The gate requires at least five tests and test methods whose names contain: `test_unsafe_path…`; `test_only_history_ref…`; `test_never_push…`; `test_transport…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-4**: A project lesson moves up to the shared repository two ways. buildctl suggests it when the same problem shows up in a second project, and the operator approves or declines. The operator can also move any project lesson up by hand at any time. JJ chose both (C).
- **D-11**: A project names the shared repository and an exact commit of it in build.yaml. The shared repository also keeps the list of projects that share lessons, which the operator edits with a buildctl command. To suggest a lesson for sharing, buildctl reads the other listed projects history, read-only. Claude made this call.
- **D-15**: To read another project's history, buildctl fetches only that project's history reference on the host, with the operator's normal git access, into a local cache. A local clone path also works. Tests use local repositories only. Claude made this call after the roadmap review (F-7).
- **D-23**: buildctl only fetches from https, ssh and local path addresses, with other git transports turned off, the address passed after --, into bare caches with hooks off, and reads files with git show at a pinned commit, never a checkout. Addresses are checked when they are written and again before every fetch. Claude made this call after the third roadmap review (F-35, F-37, F-39).

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `buildctl/`
- `tests/`
- `ui/buildctl_ui/`
- `ui/uitests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_48.md`

## Acceptance

- `docs/handoffs/PHASE_48.md` exists.
- `tests/test_lesson_promotion.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
