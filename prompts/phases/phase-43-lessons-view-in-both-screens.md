# Phase 43: Lessons view in both screens

## Objective

The web console and the terminal UI show lesson drafts with their evidence in plain words and let the operator approve, edit or decline each one through the same code as the CLI.

Match the look of the debate decision panel. Every answer goes through the CLI decide command, so the screens never change state another way. Show pending lessons waiting for apply, and offer apply when the CLI's JSON says it is allowed.

Read drafts, pending lessons and the apply state from the CLI's `--json` output, and send every answer through the CLI.

**Tests this phase must add** (in `ui/uitests/test_lessons_view.py`): both screens list drafts with evidence; each answer calls the CLI; a stale nonce shows a plain error; apply is offered only when the CLI's JSON says it is allowed.

The gate requires at least four tests and test methods whose names contain: `test_stale_nonce…`; `test_calls_cli…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-7**: An AI writes each lesson draft from the findings and the fixes that worked: what went wrong and what to do instead. It is a recorded, budgeted call of about a dollar per draft. The operator approves every draft before it counts. JJ took the recommendation (B).
- **D-14**: While a build is running, nothing writes into a project's lessons folder. Approved lessons, ruling lessons and retirements wait in a pending area in buildctl's control folder. The operator moves them in with one command when the build is idle or at a checkpoint, then commits and pins. Claude made this call after the roadmap review (F-3, F-4).

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `ui/buildctl_ui/`
- `ui/uitests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_43.md`

## Acceptance

- `docs/handoffs/PHASE_43.md` exists.
- `ui/uitests/test_lessons_view.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
