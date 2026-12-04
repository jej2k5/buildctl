# Phase 22: Discovery adds specialists to a pinned roadmap

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone. Section "Open questions, settled", the last item. Also `docs/planning/discovery-scope.md`, "Amendment mode is probably the bigger use case".

Discovery v1 only drafts new roadmaps. Build the narrow part of amendment mode that lets it add a roster and picks to an existing project.

## Do

- `read_trusted_roadmap` and `read_handoffs` tools: the current pinned `build.yaml` and each completed phase's handoff (known debt and next action).
- Amendment sessions may add or change a roster, briefs and picks, and may append phases or change phases that haven't run. A completed phase is read-only, including its picks; trying to change it is a record error naming the phase.
- Amendment runs only while the build is idle, paused, or stopped at a checkpoint, since the result needs a fresh `trust init`. Refuse otherwise with a plain-words message.
- Finalize writes the amended `build.yaml` and briefs and shows the diff against the pinned roadmap. The operator commits and pins, as for a new roadmap.
- Document amendment mode in the discovery chapter of the manual.

## Tests

Reading the pinned roadmap and handoffs; adding a roster and picks to unrun phases; changing a completed phase is refused; amendment refused while a build runs; the finalized `build.yaml` validates and leaves completed phases byte-identical.

Write the handoff at `docs/handoffs/PHASE_22.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
