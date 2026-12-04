# Phase 20: Discovery proposes specialists and per-phase picks

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone. Sections "The flow", steps 1 and 2, and "Open questions, settled" on example templates.

## Do

- `buildctl-discover` (under `discover/`) gains tools to propose a roster entry (name, paths, skills, reviewer_only, reason, brief text) and to set a phase's picks (name and reason per pick), alongside `propose_phase`.
- Carry templates for frontend, data, security and tests briefs in the package. The interview prompt (`discover/buildctl_discover/protocol/interview.md`) tells the agent to read the repo's stack, adapt templates to it, propose only specialists the repo gives a reason for, and give every pick a reason tied to what the phase touches.
- Each proposal shows its estimated extra cost per phase from the configured costs.
- `finalize` writes the roster into `build.yaml` and each brief to `prompts/specialists/<name>.md`, in the phase 15 shape.
- A roadmap with no specialists finalizes exactly as today.

## Tests

Proposing, editing and removing roster entries and picks through the tools; finalize writes the phase 15 shape and the brief files; the written `build.yaml` validates with the kernel's validator; no specialists means today's output byte for byte.

Write the handoff at `docs/handoffs/PHASE_20.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
