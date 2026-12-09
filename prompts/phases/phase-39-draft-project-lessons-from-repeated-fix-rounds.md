# Phase 39: Draft project lessons from repeated fix rounds

## Objective

For each request from the repeat-finding phase, buildctl asks an AI to draft a lesson from those findings and the fixes that worked, in the sandbox with an empty workspace, as a recorded, budgeted call between phases or on demand, and keeps the draft for the operator.

Read draft requests from the store the repeat-finding phase built, and write each result back to it. Do not change the detection rule.

Drafting is set up in build.yaml under the new top-level `lessons` section: `"draft": {"command": [...], "cost_usd": <number>}`. Not a new role and not a new entry in `operation_cost_usd`; the installed buildctl refuses both. With no `draft` section, drafting is off and nothing else changes.

The drafting command runs inside the same sandbox and with the same sign-in handling the reviewer role uses, with an empty read-only workspace in place of the project, so it cannot read project files even if its tools are on. Drafting supports the Claude Code CLI only for now. buildctl adds `--tools ""` (every built-in tool off), `--strict-mcp-config` with no MCP configuration (no MCP servers), and `--setting-sources project,local` run from the empty workspace (none of the operator's settings, plugins or hooks) to the command itself. The configured command may hold only the path to the Claude Code CLI and, optionally, `--model` with a model name; buildctl builds every other argument, and refuses a configured command with anything else. Tests check the sandbox command line and the empty workspace with a stand-in launcher; never start a real sandbox from a test, because the gate already runs inside one. The history entries behind the draft go in the prompt; nothing else does. Between phases, after one finishes and before the next starts, buildctl runs the repeat-finding phase's detection and then drafts any new requests; `buildctl lessons draft` does the same on demand. The on-demand command takes the supervisor's lock and refuses while a build is running, so only one writer ever touches the budget. The call is recorded like every agent call; it reserves `cost_usd` before it runs and settles to the reported cost after, counting toward the daily cap, and is skipped with a notice when the cap would be exceeded. It returns a valid lesson file or nothing. Keep the drafting prompt as a string constant in the module that uses it, so it is always installed.

Drafts are kept in buildctl's control folder, never in the repository. 

**Tests this phase must add** (in `tests/test_lesson_drafting.py`): a request in the store makes one drafting call; the stand-in launcher shows the sandbox and the empty workspace; the call reserves its price and settles to the reported cost; drafting is skipped when the cap would be exceeded; detection and drafting run between phases and on demand, starting from history with no request yet; the command gets `--tools ""`, `--strict-mcp-config` and `--setting-sources project,local` added; a configured command with any argument other than the CLI path and `--model` is refused, including `--mcp-config`, `--settings`, `--add-dir`, `--plugin-dir` and `--permission-mode`; the on-demand command refuses while a build is running; a malformed draft is discarded with a warning; drafting is off without a draft section.

The gate requires at least five tests and test methods whose names contain: `test_sandbox…`; `test_budget…`; `test_between_phases…`; `test_off_without_config…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-7**: An AI writes each lesson draft from the findings and the fixes that worked: what went wrong and what to do instead. It is a recorded, budgeted call of about a dollar per draft. The operator approves every draft before it counts. JJ took the recommendation (B).
- **D-12**: The drafting AI runs on the host as a recorded, budgeted call with no write access. It sees only the history entries behind the draft. Claude made this call.
- **D-24**: The drafting command runs inside buildctl's existing agent sandbox with an empty read-only workspace and no access to the project, so it cannot read files even if its tools are on. Claude made this call after the third roadmap review (F-33).
- **D-26**: Drafting runs between phases, after a phase finishes and before the next starts, and on demand with a buildctl command. It is skipped with a notice when the daily cap would be exceeded. It reserves its price before the call and settles to the reported cost after, like other agent calls. It uses the same sandbox and sign-in handling as the reviewer role, with an empty workspace in place of the project. Claude made this call after the fourth roadmap review (F-54, F-55, F-57).
- **D-31**: Lesson drafting is set up under the new lessons section of build.yaml, not as a new agent role, because the installed buildctl refuses unknown roles and unknown paid operations. It is off unless set. For now it runs only with the Claude Code CLI, and buildctl itself adds the flag that turns off every tool (--tools "") and refuses a configured command that sets tools another way. With no tools, text in the history cannot make it read files or send anything, even though it signs in and has network like the reviewer. It also runs with an empty workspace. Claude made this call after the tenth roadmap review (F-176).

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
- `docs/handoffs/PHASE_39.md`

## Acceptance

- `docs/handoffs/PHASE_39.md` exists.
- `tests/test_lesson_drafting.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
