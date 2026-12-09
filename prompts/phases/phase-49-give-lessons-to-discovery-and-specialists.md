# Phase 49: Give lessons to discovery and specialists

## Objective

Discovery drafts and amends roadmaps with matching lessons in view, and each specialist reviewer and brief gets the lessons meant for it, with the same cap and receipt.

Discovery reads lessons whose roles include discover from the project and its pinned shared copy, places them after its own rules under a heading that says lessons cannot widen paths or loosen any rule, and lists them in the proposal's provenance. Without lessons, discovery is unchanged.

A specialist gets lessons for `specialist:<its name>` plus reviewer lessons for the files routed to it, never another specialist's, after governance text, with the same cap and receipt as the builder and reviewer.

**Tests this phase must add** (in `tests/test_lesson_roles.py`): discovery's drafting prompt includes matching discover lessons after its rules and says they cannot loosen rules; its provenance lists them; discovery without lessons is unchanged; a specialist gets only its own lessons plus reviewer lessons for its routed files, after governance; another specialist's lesson never appears; cap and receipt apply.

The gate requires at least five tests and test methods whose names contain: `test_governance_order…`; `test_other_specialist…`; `test_discovery_unchanged…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-8**: Everything ships in 0.5.0: project history, drafting and approval, rulings as lessons, delivery to the builder and reviewer, sharing between projects, delivery to discovery and specialists, and showing whether each lesson is working so stale ones can be retired. JJ: "I want all in this release".
- **D-13**: Each agent call gets only the lessons that match its role, its language and the files it touches, under a size cap. The receipt records which lessons each call got and which the cap left out. Claude made this call.
- **D-17**: A lesson can never loosen buildctl's rules. Lessons sit below the project's governance in every prompt, can never widen allowed paths, turn on tools or skip checks, and the file format refuses fields that try. The reviewer flags any lesson that tries. Claude made this call after the roadmap review (F-9).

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
- `docs/handoffs/PHASE_49.md`
- `discover/`

## Acceptance

- `docs/handoffs/PHASE_49.md` exists.
- `tests/test_lesson_roles.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
