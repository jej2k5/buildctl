# Phase 36: Keep each project's build history with its receipts

## Objective

After every phase, including one that stopped, buildctl records that phase's findings, debate results and stop reason in the project repository next to the receipts, with secrets removed, so a build on any machine leaves its history where every other machine can read it.

Each machine stores history on its own reference, `refs/buildctl/history/<machine id>`, beside `refs/buildctl/evidence`, and pushes it whenever receipts are pushed. Two machines never write the same reference, so no merge is needed. This phase builds only the writer and the reference. The command that shows history and the backfill of older phases come in the next phase.

One entry per phase attempt, with exactly these fields: project id; machine id; phase and attempt; each finding's claim_key, kind, path, line, claim, rationale and the verdict, and whether a paid fix round ran after it; and the attempt's own handoff summary. Whether a later attempt resolved a finding, and what fixed it, is worked out when history is read, by linking an attempt to the next one; entries are never rewritten; each debate's result, both sides' last positions, and the operator's answer when the operator decided; the stop code and its plain words; dates; buildctl version. Every text field goes through the existing redaction. Never code, prompts, diffs or file contents.

**Project id.** The git remote address, normalized: scheme, any user name and password or token, the `.git` suffix and letter case removed, so `https://user:token@github.com/Org/Repo.git` and `git@github.com:org/repo` give the same id with no credentials in it. Fall back to the hash of the first commit when there is no remote.

**Machine id.** A random id created once and kept in buildctl's state folder, never the host name, because the reference gets pushed. The operator may set a short label for it; store the label, not the host name.

History entries are written by buildctl itself, like receipts, so they sit outside the only-reviewed-bytes rule. Say so in the manual's trust chapter. (The operator has recorded this in `PRODUCT.md` and `docs/planning/shared-lessons.md`; this phase must not touch either.)

Free text is written by agents and can quote code. Before writing, redact, then remove fenced and indented code blocks and lines that look like diff markers, then cap each text field at 1500 characters, then redact again, so a secret cut at the cap can never slip through.

**Tests this phase must add** (in `tests/test_project_history.py`): a finished phase and a stopped phase each write one entry; the entry holds exactly the listed fields; secrets are redacted; no code, prompt or diff text can enter an entry; the reference is pushed exactly when receipts are pushed; the same project with two local paths and one remote gets one id; a remote with an embedded user and token gives an id with no credentials (build the token from pieces at run time); a project with no remote uses its first commit; the machine id is stable and is not the host name. Use local bare repositories only; two machine ids write to two references and neither push is rejected; a claim containing a code block and diff lines is stored without them; long text is capped; a secret that straddles the cap is still removed (build it from pieces); the fix-round field is set; resolution and fix are read by linking an attempt to the next.

The gate requires at least five tests and test methods whose names contain: `test_credential…`; `test_no_code…`; `test_stopped…`; `test_two_machines…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-3**: Build history travels in each project repository, next to the receipts buildctl already pushes, so a Linux build server needs no new access. Follows from D-2.
- **D-10**: Build history is kept on its own branch-like reference in the project repository, next to the receipts, and is pushed when receipts are pushed. buildctl writes it after every phase, including phases that stopped. It holds only findings, debate results and stop reasons, with secrets removed, never code, prompts or diffs. A project is known by its git remote address, so the same project built on a Mac and a Linux machine counts once. Claude made this call.
- **D-18**: History entries are written by buildctl itself, like receipts, so they sit outside the rule that only reviewed bytes are committed. No code, prompt or diff text may enter one. Claude made this call after the roadmap review (F-12).
- **D-22**: Each machine pushes its history to its own reference, refs/buildctl/history/<machine id>, so two machines never write the same reference and no merge is needed. Claude made this call after the third roadmap review (F-30).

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
- `docs/handoffs/PHASE_36.md`

## Acceptance

- `docs/handoffs/PHASE_36.md` exists.
- `tests/test_project_history.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
