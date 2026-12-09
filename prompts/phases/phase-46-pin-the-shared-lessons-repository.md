# Phase 46: Pin the shared lessons repository

## Objective

A project can name the shared repository and an exact commit in build.yaml. buildctl copies the matching shared lessons in, pins them with trust init, and delivers them alongside the project's own. The shared repository also keeps the list of projects that share lessons.

`build.yaml` accepts `lessons: {"shared": {"source": <git url or path>, "commit": <full sha>}}` alongside the `draft` section. `buildctl lessons sync` copies the matching active shared lessons at that commit into `lessons/shared/`, records source and commit, and never commits. It refuses while a build is running. At a checkpoint or when idle it is allowed, and it sets the same resume guard as apply, with the same message, until the operator commits and pins. trust init fingerprints `lessons/shared/` like `lessons/`. Sync from a git address runs on the host; tests use local paths only. Fetch with the safe fetch helper from the backfill phase into a bare cache, and read files with `git show` at the pinned commit, never a checkout. Every shared lesson passes the lesson parser, including the widening refusal, before it is copied.

Treat the shared repository as untrusted content. Refuse symlinks, names with `..`, absolute names and files outside the lessons layout, using the existing safe-path helpers, before anything is written.

`buildctl lessons status` says whether the copy matches its pin and whether the source moved on. A copy whose commit differs from its pin is reported and not delivered. When a project lesson and a shared lesson say the same thing (the same title or the same check after lowercasing and removing punctuation), the project one wins and the receipt says so. The project list commands are the next phase.

"Running" means the build state is running, as the supervisor's lock shows; idle, paused and waiting at a checkpoint are not running. Use the one helper the backfill phase builds for this.

**Tests this phase must add** (in `tests/test_shared_lessons.py`): sync copies only matching active shared lessons at the pinned commit; a bad commit or unknown key is refused; sync refuses while a build is running; a symlink, a `..` name and a file outside the layout are refused; trust init fingerprints lessons/shared/; a copy off its pin is reported and not delivered; status reports in step, behind and missing; a project lesson wins over a matching shared one; an `ext::` address and an address starting with a dash are refused before git runs; a shared lesson with a widening field is refused; resume after a sync without a new pin refuses.

The gate requires at least five tests and test methods whose names contain: `test_symlink…`; `test_dotdot…`; `test_refuses_while_running…`; `test_transport…`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

## Implements

- **D-2**: Two levels of lessons. Each project keeps its own build history and its own lessons in its own repository. A separate shared repository holds the lessons every project can learn from. JJ: "keep the lessons learned from each project within its own repo along with a shared repo for projects to learn from."
- **D-11**: A project names the shared repository and an exact commit of it in build.yaml. The shared repository also keeps the list of projects that share lessons, which the operator edits with a buildctl command. To suggest a lesson for sharing, buildctl reads the other listed projects history, read-only. Claude made this call.
- **D-16**: Shared lessons are copied into lessons/shared/ in the project, pinned by trust init like the project's own lessons. Syncing from a git address runs on the host; tests use local paths only. Claude made this call after the roadmap review (F-8).
- **D-21**: Moving pending lessons in is allowed when the build is idle or at a checkpoint. A build then refuses to resume until the operator commits and pins again, and says so in plain words. Shared lesson sync and history backfill refuse to run while a build is running. Claude made this call after the second roadmap review (F-9, F-12, F-21).
- **D-23**: buildctl only fetches from https, ssh and local path addresses, with other git transports turned off, the address passed after --, into bare caches with hooks off, and reads files with git show at a pinned commit, never a checkout. Addresses are checked when they are written and again before every fetch. Claude made this call after the third roadmap review (F-35, F-37, F-39).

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
- `docs/handoffs/PHASE_46.md`

## Acceptance

- `docs/handoffs/PHASE_46.md` exists.
- `tests/test_shared_lessons.py` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- `/Users/Shared/buildctl-gate/bin/python -c ...` (multi-line; see `build.yaml`) exits 0, sandboxed with no network.
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen, lessons_never_loosen_rules, lessons_folder_written_only_by_operator_commands, history_holds_no_code_prompts_or_diffs, lesson_decisions_are_operator_only.
