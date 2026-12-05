# Phase 23: Record what each agent call reports it cost

Spec: `docs/planning/specialist-agents.md`, section "Decided 2026-12-04, later: real cost comes before the benchmark", rules 1 and 4. It overrides earlier sections where they differ.

buildctl budgets every call at a flat rate. The agents report their real usage in their own output, and buildctl already parses it (`reported_usage` in `buildctl/supervisor/evidence.py`), but nothing keeps it. Keep it.

## Do

- When an agent call ends, write one line to a new usage log, `usage.jsonl`, next to `costs.jsonl` in the control folder: the time, phase, operation id, role, CLI, the flat amount reserved, the reported cost in dollars when the CLI gives one (Claude's `total_cost_usd`), and the reported token counts (input, cached input, cache write, output). A call that reported nothing gets a line saying so. Don't write it if the call never started.
- Don't change `costs.jsonl` or its reader. Its reader treats any line without exactly its five fields as corrupt and refuses paid work; old ledgers must keep loading.
- When a phase completes, put each call's reported usage into the phase receipt next to its existing row, marked as the agent's word. Receipts written before this phase must still pass `buildctl evidence verify` unchanged.
- A new read-only command, `buildctl costs`, prints per phase: calls, the flat amount, the reported dollars, and tokens per CLI, with a total. It reads the usage log, and for phases older than the log it falls back to the agent records still on disk, saying which phases it read from records and that pruned attempts are missing.
- Codex reports tokens only. Show them as tokens; don't invent a price.
- Add the command to the manual's cost or reference chapter.

## Tests

With recorded fake Claude and Codex streams (see `tests/fixtures/agent_streams/`): a finished call writes one usage line with the right fields; a call with no usage writes a "not reported" line; old `costs.jsonl` files still load; a new receipt carries reported usage and an old receipt still verifies; `buildctl costs` totals match the log and fall back to records for older phases.

Write the handoff at `docs/handoffs/PHASE_23.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
