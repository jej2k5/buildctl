# Phase 50: Show whether each lesson is working

## Objective

For each lesson, buildctl counts how often its problem showed up before and after it was pinned, across every machine's history, shows the trend in plain words, and flags lessons that stopped matching or keep being overruled so the operator can retire them.

Fetch history first with the backfill phase's fetch helper. For each lesson, count how often its problem showed up before and after the project pinned it (the first history entry that lists the lesson as delivered), across every machine's history, using the delivered and cited lesson ids history now records. Show the trend in plain words: still recurring, fading or gone, with counts, and whether problems were caught on first review or after a fix round.

Use an injectable clock. Flag a lesson with no matching call in 60 days. Practices have no build evidence, so for a practice show only how often it was delivered and cited, and how often citations were overruled. Before a lesson was pinned, its problem is matched with the repeat-finding phase's grouping rule against the lesson's evidence. A citation is overruled when the cited finding was dismissed or the operator ruled against it in a debate. "Often overruled" means overruled three or more times and in more than half of its citations. `buildctl lessons retire ID --reason TEXT` sends the change through the pending area and apply step. Retiring a shared (`S-`) lesson writes a retirement record in `lessons/retired/`, inside the governed `lessons/` folder and outside `lessons/shared/`, so trust init pins it and the shared copy stays on its pin; retiring is always the operator's act. Reads history only; no model call. Show trends in `lessons list` and add them to `--json` output. The screens come in the next phase.

**Tests this phase must add** (in `tests/test_lesson_measuring.py`): fixture history gives recurring, fading and gone trends with counts; first-review and fix-round catches are counted separately; with the injected clock, a lesson unmatched for 60 days is flagged; an often-overruled lesson is flagged by the stated rule; retire goes to the pending area and never commits; a retired lesson is no longer delivered; a problem seen only in a second machine's history is counted; retiring one shared lesson leaves the others delivered.

The gate requires at least five tests and test methods whose names contain: `test_clock…`; `test_overruled…`; `test_retire_pending…`; `test_retire_shared…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-1**: Success counts both ways: a known problem is caught sooner in each build, and repeat problems fall over time. JJ: "both".
- **D-8**: Everything ships in 0.5.0: project history, drafting and approval, rulings as lessons, delivery to the builder and reviewer, sharing between projects, delivery to discovery and specialists, and showing whether each lesson is working so stale ones can be retired. JJ: "I want all in this release".
- **D-14**: While a build is running, nothing writes into a project's lessons folder. Approved lessons, ruling lessons and retirements wait in a pending area in buildctl's control folder. The operator moves them in with one command when the build is idle or at a checkpoint, then commits and pins. Claude made this call after the roadmap review (F-3, F-4).
- **D-27**: Before reading history, buildctl fetches every machine's history references for the project from its remote on the host, with the same address checks as other fetches. History listing, drafting and measuring all use that one fetch. Claude made this call after the fourth roadmap review (F-53).
- **D-29**: Retiring a shared lesson writes a retirement record in the project, outside lessons/shared/, so the shared copy stays on its pin and the other shared lessons keep being delivered. Claude made this call after the fifth roadmap review (F-78).
- **D-32**: Besides lessons learned from builds, an operator can write practices: their own house rules that no AI could know, such as how commits are written or which tools to use. A practice has no build evidence; instead it records that an operator decided it, with that operator's name and the date, taken from whoever runs the command. Nothing names a particular person. Practices can live in a project or in the shared repository and are delivered, capped and measured like lessons. General engineering advice is out of scope. JJ chose A, and added: "dont hard code it as from JJ, remember this is an open source project and the goal is to make this reusable for anyone using buildctl".

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `buildctl/`
- `tests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_50.md`

## Acceptance

- `docs/handoffs/PHASE_50.md` exists.
- `tests/test_lesson_measuring.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
