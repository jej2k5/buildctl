# Phase 41: Resume safely after lessons change

## Objective

After pending lessons are moved in, or shared lessons are synced, a build will not resume until the operator commits and pins again, and trust init at a checkpoint keeps the build's progress so it can then resume.

Read the record apply leaves when lessons changed. Until the operator commits and runs trust init, `buildctl resume` and `buildctl run` refuse with one plain sentence saying lessons changed and how to pin them. Check what trust init does today while a build waits at a checkpoint; make it allowed there and keep the build's progress, phase attempts and budget only when every change since the last pin is under `lessons/`. If anything else governed changed (build.yaml, PRODUCT.md, DESIGN.md, the roadmap, prompts, skills), trust init at a checkpoint behaves exactly as it does today. Change trust code only as much as that needs. Sync uses the same guard later.

**Tests this phase must add** (in `tests/test_lesson_resume.py`): resume after an apply without a new pin is refused in plain words; apply, commit, trust init, resume continues from the checkpoint; trust init at a checkpoint keeps completed phases, attempts and spent budget; a build with no lesson change resumes as today; the guard clears after a pin; a change to any governed file outside `lessons/` gets today's trust init behaviour, not kept progress.

The gate requires at least five tests and test methods whose names contain: `test_resume_refused…`; `test_resume_after_pin…`; `test_keeps_progress…`; `test_other_governed_change…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-14**: While a build is running, nothing writes into a project's lessons folder. Approved lessons, ruling lessons and retirements wait in a pending area in buildctl's control folder. The operator moves them in with one command when the build is idle or at a checkpoint, then commits and pins. Claude made this call after the roadmap review (F-3, F-4).
- **D-21**: Moving pending lessons in is allowed when the build is idle or at a checkpoint. A build then refuses to resume until the operator commits and pins again, and says so in plain words. Shared lesson sync and history backfill refuse to run while a build is running. Claude made this call after the second roadmap review (F-9, F-12, F-21).

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `buildctl/`
- `tests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_41.md`

## Acceptance

- `docs/handoffs/PHASE_41.md` exists.
- `tests/test_lesson_resume.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
