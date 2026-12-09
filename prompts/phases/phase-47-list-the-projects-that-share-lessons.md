# Phase 47: List the projects that share lessons

## Objective

The operator can add, remove and list the projects that share lessons in a shared repository checkout, so buildctl knows whose history to read when it suggests moving a lesson up.

Add `buildctl lessons projects add|remove|list` to edit `projects.json` at the top of a shared checkout, uncommitted. The checkout is given by `--checkout PATH`, else the `BUILDCTL_LESSONS_CHECKOUT` environment variable, else the project's shared source when it is a local path. Each entry has `id`, `name` (the project's short name, from `lessons.name`), `fetch` and `label`. Adding an entry whose `name` is already used by another project is refused. Each entry names a project by the same project id the history uses and where to fetch it from. Strip any password or token from an https address before writing it. Keep the ssh login in addresses such as `git@github.com:org/repo`; it is needed. Refuse an entry whose local path is unsafe.

Check each fetch address when it is written: https, ssh or a local path only, never another git transport or anything starting with a dash.

**Tests this phase must add** (in `tests/test_lesson_projects.py`): add, remove and list change the file as expected and never commit; an address with an embedded token is stored without it (build the token from pieces); a duplicate is refused; a second project with the same short name is refused; an unsafe local path is refused; list prints plain words; an `ext::` address is refused when written; an ssh address keeps its login.

The gate requires at least five tests and test methods whose names contain: `test_credential…`; `test_unsafe…`; `test_uncommitted…`; `test_transport…`; `test_duplicate_name…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-11**: A project names the shared repository and an exact commit of it in build.yaml. The shared repository also keeps the list of projects that share lessons, which the operator edits with a buildctl command. To suggest a lesson for sharing, buildctl reads the other listed projects history, read-only. Claude made this call.
- **D-23**: buildctl only fetches from https, ssh and local path addresses, with other git transports turned off, the address passed after --, into bare caches with hooks off, and reads files with git show at a pinned commit, never a checkout. Addresses are checked when they are written and again before every fetch. Claude made this call after the third roadmap review (F-35, F-37, F-39).

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `buildctl/`
- `tests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_47.md`

## Acceptance

- `docs/handoffs/PHASE_47.md` exists.
- `tests/test_lesson_projects.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
