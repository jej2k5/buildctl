# Phase 44: Debate rulings become lessons

## Objective

When the operator decides a debate, buildctl writes a project lesson from that ruling with both sides and the operator's answer as evidence, with no second approval, ready to commit.

After the operator decides a debate and the decision is recorded, buildctl writes a lesson from that ruling into the pending area, through the shared helper from the approval phase, marked as from a ruling. It needs no second approval: it is listed as approved and waits only for apply. Build the lesson's title, body and check only from the operator's answer and note, with a fixed template for the title when the note is short. Scope paths come from the finding's path after the safe-path checks. When the operator left no note, the ruling becomes an ordinary draft for approval instead. The finding's claim goes in the evidence only. Both agents' last positions go in the evidence only, redacted. The result passes the lesson parser, including the widening refusal, before it enters the pending area. Scope from the finding's path and the project's languages; roles reviewer and implementer.

A failure to write it never undoes the decision; it is logged and shown as a warning. Debates the agents settle themselves do not become lessons.

**Tests this phase must add** (in `tests/test_ruling_lessons.py`): deciding a debate puts one ruling lesson with both positions and the operator's note in the pending area, marked approved; scope follows the finding's path; an agent-settled debate writes none; a write failure keeps the decision and logs a warning; the next phase runs normally after a ruling; a debate position that tells agents to widen paths never reaches the lesson body or check; a claim that tells agents to widen paths never reaches the body or check; a ruling with no note becomes an ordinary draft.

The gate requires at least five tests and test methods whose names contain: `test_agent_settled…`; `test_write_failure…`; `test_pending…`; `test_position_injection…`; `test_claim_injection…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-6**: A debate ruling the operator decides becomes a project lesson automatically, with no second approval, because the operator already made the call. Carried over from JJ, 2026-12-03, and kept in this interview.
- **D-14**: While a build is running, nothing writes into a project's lessons folder. Approved lessons, ruling lessons and retirements wait in a pending area in buildctl's control folder. The operator moves them in with one command when the build is idle or at a checkpoint, then commits and pins. Claude made this call after the roadmap review (F-3, F-4).
- **D-28**: A ruling lesson's wording comes only from the operator's answer and note. When the operator left no note, the ruling becomes an ordinary draft for approval instead of a lesson on its own. Claude made this call after the fourth roadmap review (F-68).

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
- `docs/handoffs/PHASE_44.md`

## Acceptance

- `docs/handoffs/PHASE_44.md` exists.
- `tests/test_ruling_lessons.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
