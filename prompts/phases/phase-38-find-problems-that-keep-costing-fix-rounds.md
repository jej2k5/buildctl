# Phase 38: Find problems that keep costing fix rounds

## Objective

buildctl finds, in every machine's history for a project, the same problem followed by a paid fix round in two phases, and keeps one store of draft requests and declined ones, so the drafting phase has exact inputs.

Fetch history first with the backfill phase's fetch helper, then detect repeats from every machine's history: same finding kind and a similar claim_key or claim after removing paths, numbers and names, each one followed by a paid fix round. Two phases with such a repeat make a draft request. Keep the rule simple, deterministic and written down in the module; later phases reuse it for promotion suggestions and measuring.

Keep requests and declines in one store in the lessons area of buildctl's control folder: `requests.json` and `declined.json`, keyed by the repeat's group key, with a small read and write interface. The drafting and approval phases use this store. A declined group never makes a new request. No model call in this phase.

**Tests this phase must add** (in `tests/test_lesson_repeats.py`): two phases with the same problem each followed by a paid fix round make one request; one occurrence makes none; a problem without a fix round makes none; a repeat seen only in a second machine's history counts; a declined group makes no new request; the same history always gives the same requests in the same order.

The gate requires at least five tests and test methods whose names contain: `test_fix_round…`; `test_other_machine…`; `test_declined…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-5**: buildctl drafts a project lesson for the operator to approve when the same problem caused a paid fix round in two phases of that project. One-off mistakes do not become lessons. JJ took the recommendation.
- **D-27**: Before reading history, buildctl fetches every machine's history references for the project from its remote on the host, with the same address checks as other fetches. History listing, drafting and measuring all use that one fetch. Claude made this call after the fourth roadmap review (F-53).

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `buildctl/`
- `tests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_38.md`

## Acceptance

- `docs/handoffs/PHASE_38.md` exists.
- `tests/test_lesson_repeats.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
