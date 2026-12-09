# Phase 35: Lesson files and where they live

## Objective

A lesson is one small file with what went wrong, what to do instead, a check a reviewer can apply, where it applies, and the evidence behind it. buildctl reads, checks and writes these files the same way for a project's own lessons folder and for the shared repository, without adding any outside library.

Required fields: id (`L-` and a number for a project lesson, `S-`, a short project name and a number for a shared one, such as `S-mcpxy-12`), title, status (active or retired), where it applies (languages, paths, roles: discover, implementer, reviewer, specialist:<name>), decided date, evidence (at least one item naming project, phase, kind and reference), and the reviewer check. An entry has a `kind`: `lesson` or `practice`. A lesson without evidence is refused. A practice is an operator's own house rule: instead of evidence it has `decided_by` (the operator's name) and the date, and is refused without them. Never hard-code a person's name anywhere; buildctl is used by many operators. Front matter is a small fixed subset buildctl parses itself; refuse anything outside it, naming the file and line. Writing then reading gives back the same bytes.

A lesson can never loosen buildctl's rules: refuse any field outside the fixed set, including anything naming allowed paths, tools, commands or skipped checks.

Languages come from file extensions. Write one small table from extension to language (python, typescript, javascript, go, rust, sql, markdown and so on), a function that gives a phase's languages from its allowed paths and changed files, and one that gives a project's from the files it holds. `any` matches everything.

Add read-only `buildctl lessons list` and `buildctl lessons show ID`. The project's root `lessons/` folder, and only that one, is governed: add it to the governed set in `buildctl/supervisor/governance.py` next to the skills prefixes, so trust init fingerprints it and a phase can never write it. A folder named `lessons` anywhere else, such as the test fixture, is not governed. Say in the manual that trust init adds `lessons/` by itself, since `governance_documents` lists files only. **Folder layout.** Each lesson is one Markdown file named after its id, such as `lessons/L-4.md`. `lessons/shared/` holds the pinned copy of shared lessons (`S-…md`) and its source record. `lessons/retired/` holds retirement records for shared lessons. Nothing else is read; any other file or folder under `lessons/` is refused with its name. The reader treats `lessons/` and `lessons/shared/` as one delivery set, minus anything listed in `lessons/retired/`.

**Short project name.** A project's short name, used in shared ids, is set as `lessons.name` in build.yaml (lowercase letters, digits and dashes), and defaults to the last part of the project id. The shared repository refuses two projects with the same short name.

**Shared repository layout.** A shared lessons repository holds shared lessons and practices as `lessons/S-….md`, retired ones stay in place with `status: retired`, and `projects.json` sits at the top. Nothing else is read. Sync, promotion, `practice new --shared` and the project list all use this layout; write it once here as constants and a validator that later phases reuse.

Start a manual section on lessons.

Two lessons with the same id in one delivery set are refused when read. Add a small fixture folder at `tests/fixtures/lessons/` with two valid lessons, and `tests/fixtures/lessons-widening/` with one lesson that adds a field widening allowed paths; the gate runs `buildctl lessons list --repo tests/fixtures/lessons`, where `--repo` is the lessons folder itself, and checks that the same command on `tests/fixtures/lessons-widening` fails without a crash and names the refused field (`allowed_paths`) and the file. The widening fixture's extra field must be `allowed_paths`.

**Tests this phase must add** (in `tests/test_lesson_files.py`): round trip is byte-identical; each missing required field is refused by name; a lesson with empty evidence is refused; a practice without `decided_by` is refused and one with it is accepted; a line outside the subset is refused with file and line; a bad role is refused; a field that tries to widen paths or tools is refused; languages from extensions for a phase and a project; matching by role, language and path skips retired lessons; `list` and `show` print plain words and fail on a bad folder; a phase that writes into lessons/ is refused as a governed path; an `L-` and an `S-` lesson with the same number are distinct, and two lessons with one id are refused.

The gate requires at least five tests and test methods whose names contain: `test_widen…`; `test_outside_subset…`; `test_missing_evidence…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-2**: Two levels of lessons. Each project keeps its own build history and its own lessons in its own repository. A separate shared repository holds the lessons every project can learn from. JJ: "keep the lessons learned from each project within its own repo along with a shared repo for projects to learn from."
- **D-9**: Project lessons live in a lessons folder in the project repository. buildctl governs that folder like the plan: trust init pins it and an agent can never edit it. Project and shared lessons use one file format. Claude made this call; JJ asked for technical calls to be made without him.
- **D-17**: A lesson can never loosen buildctl's rules. Lessons sit below the project's governance in every prompt, can never widen allowed paths, turn on tools or skip checks, and the file format refuses fields that try. The reviewer flags any lesson that tries. Claude made this call after the roadmap review (F-9).
- **D-20**: The languages a lesson applies to are worked out from file extensions: a phase's languages from its allowed paths and changed files, a project's from the files it holds. Lessons can also say any. Claude made this call after the second roadmap review (F-14).
- **D-25**: A reviewer cites a lesson by starting a finding's rationale with "Lesson L-n." (or S-n). The review format stays at buildctl-review-v2; buildctl reads the citation from the text. Project lesson ids start with L-, shared ones with S-, and a collision is refused. Claude made this call after the third roadmap review (F-41, F-42).
- **D-32**: Besides lessons learned from builds, an operator can write practices: their own house rules that no AI could know, such as how commits are written or which tools to use. A practice has no build evidence; instead it records that an operator decided it, with that operator's name and the date, taken from whoever runs the command. Nothing names a particular person. Practices can live in a project or in the shared repository and are delivered, capped and measured like lessons. General engineering advice is out of scope. JJ chose A, and added: "dont hard code it as from JJ, remember this is an open source project and the goal is to make this reusable for anyone using buildctl".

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
- `docs/handoffs/PHASE_35.md`

## Acceptance

- `docs/handoffs/PHASE_35.md` exists.
- `tests/test_lesson_files.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c 'import subprocess, sys; r = subprocess.run([sys.executable, '"'"'-m'"'"', '"'"'buildctl'"'"', '"'"'lessons'"'"', '"'"'list'"'"', '"'"'--repo'"'"', '"'"'tests/fixtures/lessons'"'"'], capture_output=True, text=True); print(r.stdout, r.stderr); sys.exit(r.returncode != 0 or '"'"'L-'"'"' not in r.stdout)'` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c 'import os, subprocess, sys; f = '"'"'tests/fixtures/lessons-widening'"'"'; assert os.path.isdir(f), '"'"'fixture missing'"'"'; r = subprocess.run([sys.executable, '"'"'-m'"'"', '"'"'buildctl'"'"', '"'"'lessons'"'"', '"'"'list'"'"', '"'"'--repo'"'"', f], capture_output=True, text=True); out = r.stdout + r.stderr; print(out); sys.exit(not (r.returncode != 0 and '"'"'allowed_paths'"'"' in out and '"'"'.md'"'"' in out and '"'"'Traceback'"'"' not in out))'` exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
