# Phase 3: Show the reviewer what was rebuilt

Spec: `docs/planning/large-changes.md`, section 1 (steps 3 and the phase rule). Phases 1 and 2 declare generated files and rebuild them at the gate.

## Build

1. **Review evidence.** In `buildctl/supervisor/git.py` (`review_evidence`), a changed file that is declared generated and matched at the gate is not shown to the reviewer as content. Its entry says it was rebuilt by its declared command and matched, with both digests, and counts as reviewable. The source files that produced it are reviewed as normal. A declared file that did not match never reaches review (phase 2 stops first); keep that ordering true and tested.
2. **Coverage stays honest.** The review coverage record and agent evidence receipt show the generated file as "rebuilt and matched", not as "read by the reviewer". A generated file can no longer trigger `UNREVIEWABLE_DELTA` for being large.
3. **The phase rule.** Add one line to the implementer's standing instructions (find where the implementer prompt is assembled, `buildctl/supervisor/codex.py` and `protocol.py`): keep each new hand-written file under the review limit (`limits.max_review_file_bytes`), and split a module rather than grow it past the limit.

## Docs

Update `UNREVIEWABLE_DELTA` in `docs/06-stops.md` and the review chapter so they describe generated files truthfully. Rebuild the manual and add a `CHANGELOG.md` line.

## Tests

A large declared generated file that matched passes review without its bytes in the reviewer prompt; the prompt carries the rebuilt-and-matched line; coverage says so; an undeclared large new file still stops at `UNREVIEWABLE_DELTA`; the implementer prompt carries the new rule. Every existing test still passes.

Write the handoff at `docs/handoffs/PHASE_3.md`.

**Tests (operator note, 2026-12-03):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note, 2026-12-03):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and buildctl's secret scan stops any phase that changes them. Put new tests in a new test file.
