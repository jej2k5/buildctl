# Phase 45: Give project lessons to the builder and reviewer

## Objective

Each implementer call gets the pinned project lessons that match its phase as standing instructions, and each reviewer call gets their checks, under a size cap, with the receipt recording what each call got.

Match lessons to each call by role, language and the phase's paths, reading them from the trusted snapshot only. The implementer gets title and body as standing instructions. The reviewer gets each lesson's check with its id. A finding cites a lesson by starting its rationale with "Lesson " and the lesson's full id and a period, such as "Lesson L-4." or "Lesson S-mcpxy-12."; the review format stays at buildctl-review-v2 and buildctl reads the citation from that text.

Lessons sit after the project's governance text in every prompt, under a heading that says they cannot change buildctl's rules, and the reviewer is told to flag any lesson that tries.

The cap is a new optional limit `max_lesson_chars`, default 6000; a bad value is refused. Over the cap, the most specific lessons win: more path patterns that match without being `**`, then fewer languages, then newest. The rest are left out. The receipt records which lessons each call got and which were left out.

Extend the history entry with the lesson ids each call got and the lesson id each finding cited, so measuring can read them from every machine, and update the history field-list test to match.

A project with no lessons gets byte-identical prompts to today.

**Tests this phase must add** (in `tests/test_lesson_delivery.py`): the implementer gets only matching lessons; the reviewer gets each matching check with its id; mismatches are left out; lessons come after governance text; the cap drops the least specific and the receipt names them; history entries record delivered and cited lesson ids; workspace edits to lessons/ never reach a prompt; no lessons gives byte-identical prompts; a rationale starting with a project or shared lesson id (including the `S-mcpxy-12` form) is recorded as a citation; specificity orders lessons as stated.

The gate requires at least five tests and test methods whose names contain: `test_governance_order…`; `test_cap…`; `test_history_records…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-13**: Each agent call gets only the lessons that match its role, its language and the files it touches, under a size cap. The receipt records which lessons each call got and which the cap left out. Claude made this call.
- **D-17**: A lesson can never loosen buildctl's rules. Lessons sit below the project's governance in every prompt, can never widen allowed paths, turn on tools or skip checks, and the file format refuses fields that try. The reviewer flags any lesson that tries. Claude made this call after the roadmap review (F-9).
- **D-25**: A reviewer cites a lesson by starting a finding's rationale with "Lesson L-n." (or S-n). The review format stays at buildctl-review-v2; buildctl reads the citation from the text. Project lesson ids start with L-, shared ones with S-, and a collision is refused. Claude made this call after the third roadmap review (F-41, F-42).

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
- `docs/handoffs/PHASE_45.md`

## Acceptance

- `docs/handoffs/PHASE_45.md` exists.
- `tests/test_lesson_delivery.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
