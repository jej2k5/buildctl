# Phase 42: Import practices from an existing document

## Objective

An operator can point buildctl at a Markdown document of house rules and get each rule back as a practice draft in the approval list, with general advice marked, so practices they already wrote down need no retyping.

Add `buildctl lessons practice import FILE [--shared --checkout PATH]`. FILE is a Markdown or plain text file of at most 200 KB on the operator's machine; refuse anything else, and refuse a path inside `lessons/`.

Send the document's text to the drafting call from the drafting phase: the same Claude Code CLI with every tool off, no MCP servers, none of the operator's settings, an empty workspace, and the same reserve-and-settle budget charge. Ask it to return a list of practices, each a valid practice file with title, body, check and where it applies, and a flag when the rule is general engineering advice an AI already follows. Parse every result with the lesson parser, including the widening refusal; drop and report any that fail. `decided_by` is left empty in drafts and filled from the operator who approves each one, never from the document or the AI.

Every practice becomes a draft in the approval list, marked as imported, with the source file name and the section it came from as its provenance. General-advice flags show beside the draft. Nothing is written into `lessons/` or a shared checkout until the operator approves, through the same decide and apply steps as other drafts. The command takes the supervisor's lock and refuses while a build is running. With no draft section in build.yaml, it refuses and says how to set one up.

**Tests this phase must add** (in `tests/test_practice_import.py`): a document with three rules becomes three practice drafts with provenance; a rule flagged as general advice shows the flag; a returned practice with a widening field is dropped and reported; nothing reaches lessons/ before approval, and an approved import gets `decided_by` from the approving operator; the stand-in launcher shows tools off and the empty workspace; the command refuses while a build is running, and refuses a file over the size limit or inside lessons/.

The gate requires at least five tests and test methods whose names contain: `test_splits…`; `test_generic…`; `test_approval…`; `test_no_tools…`; `test_refuses_while_running…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-33**: An operator can import practices from a document they already have, such as a contributing guide, a style guide or the instruction files they give their AI tools. buildctl has the same locked-down drafting call split the document into separate practices, marks ones that look like general advice the AI already knows, and puts every one in the approval list. Nothing counts until the operator approves it. JJ asked how an operator would bring best practices in, and chose to add this.
- **D-31**: Lesson drafting is set up under the new lessons section of build.yaml, not as a new agent role, because the installed buildctl refuses unknown roles and unknown paid operations. It is off unless set. For now it runs only with the Claude Code CLI, and buildctl itself adds the flag that turns off every tool (--tools "") and refuses a configured command that sets tools another way. With no tools, text in the history cannot make it read files or send anything, even though it signs in and has network like the reviewer. It also runs with an empty workspace. Claude made this call after the tenth roadmap review (F-176).
- **D-32**: Besides lessons learned from builds, an operator can write practices: their own house rules that no AI could know, such as how commits are written or which tools to use. A practice has no build evidence; instead it records that an operator decided it, with that operator's name and the date, taken from whoever runs the command. Nothing names a particular person. Practices can live in a project or in the shared repository and are delivered, capped and measured like lessons. General engineering advice is out of scope. JJ chose A, and added: "dont hard code it as from JJ, remember this is an open source project and the goal is to make this reusable for anyone using buildctl".

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/large-changes.md`, `docs/planning/tui-phase-detail.md`, `docs/planning/live-progress.md`, `docs/planning/self-hosted-launch.md`, `docs/planning/specialist-agents.md`, `docs/planning/discovery-scope.md`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `buildctl/`
- `tests/`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_42.md`

## Acceptance

- `docs/handoffs/PHASE_42.md` exists.
- `tests/test_practice_import.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
