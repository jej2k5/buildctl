# Phase 37: See and backfill build history

## Objective

The operator can see what history each project holds and which machines wrote it, and can record history for phases that ran before 0.5.0 from this machine's local state, so drafting has the full record from day one.

Add `buildctl lessons history`: per project, which phases have entries, which machine ids (and labels) wrote them, and the newest date, so a machine that stopped reporting stands out.

Add `buildctl lessons backfill`: read this machine's state folder for the current project, including old copies with a suffix after the hash, and write the same entries the history writer writes, for phases that have none. It is repeatable and changes nothing on a second run. It refuses while a build is running for that project, and takes the supervisor's lock while it writes. It never pushes.

Before reading, fetch the other machines' history references for this project from its remote, on the host, into `refs/buildctl/history-remote/<machine id>`, never over this machine's own `refs/buildctl/history/<machine id>`, so unpushed local history is never lost. Build one safe fetch helper here that later phases reuse: https, ssh and local path addresses only, other transports turned off, the address after `--`, hooks off. Until the promotion phase, only this project's references are read. Tests use local repositories only. "Running" means the build state is running, as the supervisor's lock shows; idle, paused and waiting at a checkpoint are not running. Build this as the one shared helper; later phases reuse it.

**Tests this phase must add** (in `tests/test_history_backfill.py`): backfill writes entries for past phases from fixture state; a second run changes nothing; suffixed copy folders count as the same project; backfill refuses while a build is running; backfill never pushes; `history` lists machine ids per project; history reads every machine reference in this repository; history fetched from a second machine's push is read; an `ext::` remote is refused before git runs; this machine's unpushed entries survive a fetch.

The gate requires at least five tests and test methods whose names contain: `test_refuses_while_running…`; `test_second_run…`; `test_never_push…`; `test_other_machine…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-3**: Build history travels in each project repository, next to the receipts buildctl already pushes, so a Linux build server needs no new access. Follows from D-2.
- **D-10**: Build history is kept on its own branch-like reference in the project repository, next to the receipts, and is pushed when receipts are pushed. buildctl writes it after every phase, including phases that stopped. It holds only findings, debate results and stop reasons, with secrets removed, never code, prompts or diffs. A project is known by its git remote address, so the same project built on a Mac and a Linux machine counts once. Claude made this call.
- **D-21**: Moving pending lessons in is allowed when the build is idle or at a checkpoint. A build then refuses to resume until the operator commits and pins again, and says so in plain words. Shared lesson sync and history backfill refuse to run while a build is running. Claude made this call after the second roadmap review (F-9, F-12, F-21).
- **D-27**: Before reading history, buildctl fetches every machine's history references for the project from its remote on the host, with the same address checks as other fetches. History listing, drafting and measuring all use that one fetch. Claude made this call after the fourth roadmap review (F-53).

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
- `docs/handoffs/PHASE_37.md`

## Acceptance

- `docs/handoffs/PHASE_37.md` exists.
- `tests/test_history_backfill.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
