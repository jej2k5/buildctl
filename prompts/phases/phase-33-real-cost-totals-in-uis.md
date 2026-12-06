# Phase 33: Real cost totals in both UIs

Asked for by JJ on 2026-12-05 while watching the Yapkie build: "where can I see the actual costs in the tui?" Today both UIs show the flat charge as the phase cost and in "spending by phase". The real, agent-reported cost appears only per call, inside a phase's detail. The only total is `buildctl costs` on the command line.

## Do

- `buildctl costs --json`: the same figures `buildctl costs` prints, as one JSON document. Per phase: call count, flat total, reported dollars (or null when no call reported dollars), whether some calls reported no dollars, and token counts by CLI. Plus the build totals and the cost notices. Read-only. The plain-text output stays exactly as it is.
- Both UIs (web console and terminal UI) read those figures only by running that command, never by reading `usage.jsonl` or `costs.jsonl` themselves.
- Show the real cost next to the flat charge wherever a cost total appears:
  - The Phases list: a "Reported" column beside the existing cost column, which is renamed "Flat" so the two are not confused.
  - Progress, "spending by phase": both figures per phase.
  - A build total line in both UIs: "Flat $26.00 · Reported $7.64", plus today's figures if the data separates them.
- Plain words for gaps: when no call in a phase reported dollars (Codex reports tokens only), show "not reported", never $0.00. When only some calls reported dollars, label the figure "partial".
- Show any cost notice `buildctl costs` raises (such as reviews averaging over twice the flat rate) in both UIs as a caution line.
- Dollars always print to the cent.
- Manual: the Phases and Progress rows of the console chapter say what Flat and Reported mean and where each comes from.

## Tests

`buildctl costs --json` for: a build with no usage, a phase where only Claude reported dollars, a phase with Codex tokens only, and pruned records (the existing warning carries into the JSON). Text output of `buildctl costs` unchanged. Both UIs: the Reported column and the total line show the right figures for each case; "not reported" and "partial" appear where they should; the cost notice shows; the UIs never open the usage or cost files directly.

Write the handoff at `docs/handoffs/PHASE_33.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
