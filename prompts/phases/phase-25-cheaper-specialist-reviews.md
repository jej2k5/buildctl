# Phase 25: Keep specialist reviews cheap

Spec: `docs/planning/specialist-agents.md`, section "Decided 2026-12-04, later: real cost comes before the benchmark", rule 6. It overrides earlier sections where they differ.

A review's cost follows the size of what it is sent. Specialists split the files, but each one pays again for the shared part, and a failed review today reruns every call. Cut both, without losing coverage.

## Do

- Build every specialist review prompt with the shared part first (phase brief, then the outline from phase 16) and byte-identical across the phase's specialist calls, then the specialist's own brief and routed files. Record each prompt's size in bytes on its usage line.
- Add a reviewer setting to turn off the CLI's prompt cache for one-shot review calls, off by default (today's behaviour). Use only the CLI's documented switch; if the configured CLI has none, the setting is refused at validation with a plain-words message. The benchmark (phase 27) compares both.
- Before a phase with picks starts its reviews, compute the expected charge (each specialist, the generalist if it has files, the combining review) and check it against the daily cap and, when set, the phase limit, all at once, as phase 17 already does for the specialists. Show the estimate in `buildctl status`.
- When a review attempt fails and the implementer fixes it, the next review reruns only the specialists whose routed files changed since their last review or who raised a blocking finding. The others' verdicts carry over. The coverage check and the combining review always run again; the generalist reruns when any uncovered file changed. The receipt lists each specialist as reviewed or carried over, with the attempt it was carried from. A file that moves from one specialist to another counts as changed for both.
- No picks means today's behaviour: one generalist review, rerun in full.

## Tests

With fake agents: the shared prefix is byte-identical across a phase's specialist prompts; the cache setting reaches the CLI command when on and is refused for a CLI without a switch; the up-front estimate stops a phase whose reviews can't all be paid for; after a failed attempt only changed or blocking specialists rerun, the combining review and coverage check always do, and the receipt marks the carried ones; a rerouted file counts for both specialists; no picks reruns the generalist in full.

Write the handoff at `docs/handoffs/PHASE_25.md`.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
