# Phase 22 handoff

Discovery can open an amendment from the current pin with `buildctl-discover start --amend`. The interview can read the pinned `build.yaml` and completed handoffs. It can add roster entries and briefs, revise phases that have yet to run, and append phases. The record refuses changes to a phase that has already run and names the phase.

Finalize checks the pin and build progress again, writes the reviewed proposal, and prints the diff. It preserves completed phase entries byte for byte and keeps their original prompt files. The operator commits and pins the result. Use `--specialist-costs REVIEW COMBINE BRIEF` when adding picks to a roadmap that has no specialist rates.

## Tests

`/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` passed all 91 Discovery tests and all 75 UI tests. The kernel suite reported six failures and twelve errors. The drafts suite reported two loopback bind errors. The kernel results included denied loopback binds, denied sandbox launches, temporary-directory failures, and two documentation gate tests. `python3 docs/build.py --check` passed.

## Known debt

The amendment workflow keeps the pinned phase numbers, milestones, and checkpoints. The broader amendment workflow in `docs/planning/discovery-scope.md` remains open.

## Next action

Continue with Phase 23 and keep using the pinned specialist config shape in `docs/planning/specialist-agents.md`.
