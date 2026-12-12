# Phase 53: Docs that match 0.5.0

## Objective

Make the README and the manual describe buildctl as it is after 0.5.0, for a reader who has never seen it. Docs only, plus one test. No behaviour changes.

Each earlier phase documented its own change, so the docs grew one section per feature and nobody read them as a whole. Read the code and the CLI help, not only the existing docs, and check every claim you keep or write against them.

**What the operator found missing or wrong after 0.5.0 (fix all of these, and anything else you find):**

1. The README never mentions lessons: drafting from repeated paid fix rounds, operator approval, apply and pin, delivery to the builder, reviewer, discovery and specialists, the shared repository, practices, importing house rules, and measuring whether a lesson works.
2. The README doesn't mention specialist reviewers (such as the security reviewer), the Flat and Reported cost columns, the per-phase cost cap, the release check, or discovery's amendment mode (`buildctl-discover start --amend`).
3. The README's Development section lists test commands that no longer pass on their own: `tests/test_lesson_roles.py` imports `buildctl_discover`. Point developers at `scripts/run_tests.py`, which runs every suite with the right paths.
4. The README stacks one heading per feature under Quick start (recording, debates, the docs writer, skills, generated files) at equal weight. Restructure it so a new reader sees what buildctl is, the loop one phase goes through (ending with what buildctl learns from it), install, quick start, then a short map of features that links into the manual. Keep the install commands, the quick start, the recording flags requirement, the console, discovery and release drafts content, the images and their alt text, and the license section.
5. The Lessons chapter (`docs/10-lessons.md`) comes after Reference and Limits, has no opening that says what lessons are for, and its sections run in reverse order of use: measuring first, approving drafts last. Move it next to Running and watching (rename the file so `docs/build.py`'s filename order places it there), open with what lessons are and the rules they follow (the operator decides; a lesson only adds and cannot change allowed paths, tools, commands or checks; agents never write `lessons/`), add a short first-lesson walkthrough, and order the sections as a reader uses them: drafting, approval, practices, importing, apply and pin, delivery, measuring, retiring, sharing, file format. Keep every existing `{#id}` anchor, because other chapters and the console link to them.
6. How it works (`docs/02-how.md`) walks through one phase without lessons: say where matching lessons reach the implementer and reviewer, and what buildctl does after a phase (build history, drafting).
7. Guarantees and limits (`docs/09-limits.md`) says nothing about lessons. Add the guarantee (lessons only add, only the operator's commands write them, nothing reaches a build unpinned) and the limits: drafts are AI-written and the operator's approval is the check; "fading" and "gone" show what changed after pinning, not that the lesson caused it; build history is not signed and is public on a public repository with pushing on; a shared repository is trusted at the pinned commit. The cost bullet should say the Reported column comes from the agents and that Codex reports tokens, not dollars, so phases with Codex calls show a partial figure.
8. The banner source `.github/banner.html` has no lessons: the tagline stops at "Commit.", the "In your repo" panel has no `lessons/` folder, and no feature card covers learning. Update the HTML so the banner shows lessons alongside the existing content, in the same visual style. Don't touch `.github/banner.png`; the operator renders it on the host.

**Add one test** in a new file under `ui/uitests/` whose test method name contains `readme_links_every_chapter`. It reads the chapter IDs the manual build produces (the `## ... {#id}` headings of `docs/[0-9][0-9]*.md`, in `docs/build.py` order) and fails, naming the missing chapter, unless `README.md` links each one as `https://jej2k5.github.io/buildctl/#<id>`. This is the check that would have caught the missing Lessons link.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. Never write a literal secret-shaped string in any file.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]`. Rebuild the manual with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).

**Writing rules:** plain words, short sentences, no em dashes. Say what a feature does, not how good it is. Commands, flags, keys and file names keep their real names in backticks. Every command, flag and key you mention must exist in the code.

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `docs/planning/shared-lessons.md` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `README.md`
- `docs/0*.md`
- `docs/1*.md`
- `ui/buildctl_ui/web/docs/`
- `ui/uitests/`
- `.github/banner.html`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_53.md`

## Acceptance

- `docs/handoffs/PHASE_53.md` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- A test whose name contains `readme_links_every_chapter` exists under `ui/uitests/` (see `build.yaml`).
- The built manual places the Lessons chapter before When it stops and has a `first-lesson` section (see `build.yaml`).
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen.
