# Phase 2: Rebuild and compare generated files

Spec: `docs/planning/large-changes.md`, section 1. Phase 1 added the `generated` declaration. This phase makes the gate use it.

## Build

At the gate, after the agent's work and alongside the acceptance commands:

1. For each declared entry whose `path` is in the phase's change, run its `command` inside the same isolation backend and the same offline sandbox as the acceptance commands (`buildctl/supervisor/gates.py`), in a scratch copy of the phase workspace where the generated paths are restored to the phase base first. The agent's bytes must not be the input to their own check.
2. Compare the SHA-256 of what the command wrote at `path` with the agent's file.
3. A match passes, and the gate result records the command, the agent's digest and the rebuilt digest.
4. A mismatch, a command that fails, or a command that doesn't write the declared path stops the build at a new stop code, `GENERATED_FILE_MISMATCH`, with the path and the first differing lines (bounded and redacted like other gate output).

Entries whose path isn't in the change don't run. A generated path must still be inside the phase's allowed paths, as today.

## Docs

- A `GENERATED_FILE_MISMATCH` section in `docs/06-stops.md`, in the same shape as the others (what happened, how to clear it), and wherever stop codes are listed for the UIs (`buildctl/supervisor/inspect.py` and `phaseview.py` have the existing table). The docs tests check every stop code has a section.
- Note the offline limitation from the spec in the reference: commands that need the network can't rebuild until the network allowlist exists.
- Rebuild the manual (`python docs/build.py`) and add a `CHANGELOG.md` line.

## Tests

Kernel tests with a small generator script: a match passes and is recorded; a hand-edited generated file stops at `GENERATED_FILE_MISMATCH`; a failing command stops; a command that writes nothing stops; the rebuild doesn't see the agent's version of the file; an undeclared file is untouched by this step. Every existing test still passes.

Write the handoff at `docs/handoffs/PHASE_2.md`.

**Tests (operator note, 2026-12-03):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.
