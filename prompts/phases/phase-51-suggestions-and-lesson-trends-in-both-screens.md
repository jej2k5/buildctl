# Phase 51: Suggestions and lesson trends in both screens

## Objective

The web console and the terminal UI show each lesson's trend and retirement flags from the CLI's JSON, and let the operator retire a lesson through the CLI.

Read trends from `buildctl lessons list --json` and suggestions from `buildctl lessons suggestions --json`. Approving or declining a suggestion goes through the CLI. Retire goes through the CLI, which sends it to the pending area.

**Tests this phase must add** (in `ui/uitests/test_lesson_trends.py`): both screens show recurring, fading and gone trends and flags; both list suggestions and approve one through the CLI; retire calls the CLI; a CLI error shows in plain words.

The gate requires at least four tests and test methods whose names contain: `test_shows_recurring_fading_gone…`; `test_suggestion_calls_cli…`; `test_retire_calls_cli…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-1**: Success counts both ways: a known problem is caught sooner in each build, and repeat problems fall over time. JJ: "both".
- **D-8**: Everything ships in 0.5.0: project history, drafting and approval, rulings as lessons, delivery to the builder and reviewer, sharing between projects, delivery to discovery and specialists, and showing whether each lesson is working so stale ones can be retired. JJ: "I want all in this release".

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `ui/buildctl_ui/`
- `ui/uitests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_51.md`

## Acceptance

- `docs/handoffs/PHASE_51.md` exists.
- `ui/uitests/test_lesson_trends.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
