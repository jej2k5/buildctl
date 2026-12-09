# Phase 40: Approve lessons from the terminal

## Objective

The operator approves, edits or declines each draft from the CLI, with JSON output the screens use in the next phase. An approved lesson waits in a pending area and is moved into the project's lessons folder, uncommitted, when the build is idle or at a checkpoint.

This phase builds the CLI only. The Lessons view in the two screens is the next phase.

CLI: `buildctl lessons practice new --title TEXT --body FILE --check TEXT [--paths ...] [--languages ...] [--roles ...] [--shared --checkout PATH]` writes a practice. `decided_by` comes from the operator running it (git `user.name`, falling back to the login name), never a fixed name. A project practice goes to the pending area like an approved lesson; with `--shared` it goes into the shared checkout, uncommitted. `buildctl lessons drafts` lists drafts with their evidence in plain words, and `buildctl lessons decide DRAFT approve|decline --nonce N [--edit FILE] [--note TEXT] [--json]`. Guard answers like debate decisions: the nonce comes from `drafts --json`, and an answer is refused when the draft changed since then. With `--json`, decide prints its result, or the reason it refused, as JSON. `buildctl lessons apply --json` does the same. Agents never answer.

While a build is running, nothing writes into `lessons/`. An approved lesson goes to a pending area in buildctl's control folder. `buildctl lessons apply` moves pending lessons into `lessons/`, uncommitted, and is allowed only when the build is idle or at a checkpoint. The guard that stops a build resuming after an apply, and trust init at a checkpoint, come in the next phase. Ruling lessons and retirements later use this same pending area and apply step, so build it as one shared helper.

Decline writes to the declined store the repeat-finding phase built. An edited lesson goes through the lesson parser again, including the widening refusal, and a bad edit is refused with file and line. "Running" means the build state is running, as the supervisor's lock shows; idle, paused and waiting at a checkpoint are not running. Use the one helper the backfill phase builds for this.

The screens in the next phase may change only `ui/`, so give them everything as JSON: `buildctl lessons drafts --json` with each draft's evidence and nonce, `buildctl lessons pending --json`, and whether apply is allowed right now.



**Tests this phase must add** (in `tests/test_lesson_approval.py`): approve with and without edits puts a valid lesson in the pending area; decline is remembered; a stale nonce is refused; apply refuses while a build is running; apply works when idle and at a checkpoint and never commits; apply records that lessons changed, for the next phase's guard to read; an edit that adds a widening field is refused; `practice new` records `decided_by` from git user.name, goes to the pending area, and with `--shared` lands in the shared checkout uncommitted; drafts and pending print valid JSON with nonces and the apply state.

The gate requires at least five tests and test methods whose names contain: `test_stale_nonce…`; `test_apply_refuses…`; `test_json…`; `test_practice…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-7**: An AI writes each lesson draft from the findings and the fixes that worked: what went wrong and what to do instead. It is a recorded, budgeted call of about a dollar per draft. The operator approves every draft before it counts. JJ took the recommendation (B).
- **D-14**: While a build is running, nothing writes into a project's lessons folder. Approved lessons, ruling lessons and retirements wait in a pending area in buildctl's control folder. The operator moves them in with one command when the build is idle or at a checkpoint, then commits and pins. Claude made this call after the roadmap review (F-3, F-4).
- **D-21**: Moving pending lessons in is allowed when the build is idle or at a checkpoint. A build then refuses to resume until the operator commits and pins again, and says so in plain words. Shared lesson sync and history backfill refuse to run while a build is running. Claude made this call after the second roadmap review (F-9, F-12, F-21).
- **D-32**: Besides lessons learned from builds, an operator can write practices: their own house rules that no AI could know, such as how commits are written or which tools to use. A practice has no build evidence; instead it records that an operator decided it, with that operator's name and the date, taken from whoever runs the command. Nothing names a particular person. Practices can live in a project or in the shared repository and are delivered, capped and measured like lessons. General engineering advice is out of scope. JJ chose A, and added: "dont hard code it as from JJ, remember this is an open source project and the goal is to make this reusable for anyone using buildctl".

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `buildctl/`
- `tests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_40.md`

## Acceptance

- `docs/handoffs/PHASE_40.md` exists.
- `tests/test_lesson_approval.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
