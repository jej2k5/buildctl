# Phase 26: Specialists in both UIs

Spec: `docs/planning/specialist-agents.md`. Read "Decided 2026-12-04: discovery picks the specialists" first; it overrides the earlier sections where they differ, and its config shape is fixed for this milestone. Section "Where it goes", and "Decided 2026-12-04, later: real cost comes before the benchmark".

## Do

- Web console and terminal UI: findings and agent activity labelled with the specialist that produced them; a phase's routing (who read which file) in the phase detail; specialist and combining calls in the call timing list with their costs.
- Cost in both UIs: each call's flat charge next to what the agent reported (dollars when given, tokens for Codex), labelled as the agent's word; the phase total; the per-phase limit and what's left when one is set; and carried-over specialist reviews marked as carried; the per-phase limit stop (`PHASE_COST_LIMIT`) and its grant shown through the existing approve path. Read from the usage log and receipts phases 23 to 25 added; don't compute costs in the UI.
- The Plan view in both UIs lists each phase's picks with their reasons, and the roster with its briefs one step away.
- A build with no specialists looks exactly as it does today.
- Both UIs stay read-only except through the CLI. Follow `DESIGN.md`; plain words on screen; the terminal layout works at 80 columns.

## Tests

The model the UIs render from carries specialist labels, routing and picks; the web and terminal renderers show them; no specialists renders as before; 80-column terminal layout.

Write the handoff at `docs/handoffs/PHASE_26.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
