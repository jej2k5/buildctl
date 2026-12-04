# Phase 24: Charge the reported cost and add a limit per phase

Spec: `docs/planning/specialist-agents.md`, section "Decided 2026-12-04, later: real cost comes before the benchmark", rules 2, 3, 4 and 5. It overrides earlier sections where they differ.

Phase 23 records what agents report. Make the daily cap count it, and let an operator cap one phase.

## Do

- Keep reserving the configured flat cost before every call, as now (`buildctl/supervisor/budget.py`).
- After a call, if the reported cost is more than was reserved, charge the difference: one line in `costs.jsonl` in its existing five-field shape, provider `reported_topup`, operation id `<operation id>:topup`. If it is less, or nothing was reported, charge nothing more. A reported figure never lowers what was charged.
- A top-up that pushes the day past `max_daily_cost_usd` is still recorded (the money is spent), and the next reservation is refused with the existing budget stop.
- New optional limit `limits.max_phase_cost_usd`. When set, a reservation that would take the phase's total charge (all attempts, reservations plus top-ups) past it is refused before the call starts, and the build stops with a new stop code `PHASE_COST_LIMIT`, explained in plain words with what the phase has spent and what it needs. The operator can grant a stated extra amount once from the CLI, recorded like an extra attempt grant. The UIs pick it up in phase 26; don't edit them here. Not set means no per-phase limit. A config without it validates exactly as today.
- `buildctl status` shows the phase's charge so far and, when a limit is set, how much is left.
- When reported cost runs more than twice the flat rate across the last five calls of a kind, `buildctl status` and `buildctl costs` say so, with the average, so the operator can raise `operation_cost_usd`.
- Document the limit, the top-up rule and the new stop in the manual.

## Tests

A reported cost above the reservation writes one top-up line in the five-field shape; one below writes nothing; a top-up past the daily cap is recorded and blocks the next call; the phase limit refuses before the call starts and stops with `PHASE_COST_LIMIT`; a grant lets exactly that much more through; no limit set behaves as today; the drift notice shows after five expensive calls and not before.

Write the handoff at `docs/handoffs/PHASE_24.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
