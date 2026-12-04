# Phase 27 handoff

The specialist benchmark compares a generalist review with specialist and
combining reviews with the Claude Code prompt cache enabled and disabled.
Each run uses a new local repository and the same seeded phase change.

The fixture plants two bugs within an area and two between areas.
`benchmarks/specialists/answer_key.json` records their files, citations and
diagnoses. The report counts unique seeded bugs and unmatched findings.
Use the raw review results to check findings that cite a different line
or describe a bug in different words.

The script requires `--spend` and prints a cost estimate before any review.
The report uses agent-reported dollars from `usage.jsonl`. The paid arms use
Claude Code. A local command applies the fixture, so the comparison uses
no Codex calls.

The operator runs the paid comparison using
`benchmarks/specialists/README.md`. Tests use fake reviewers.

All four benchmark tests passed through `scripts/run_tests.py` in gate mode.
`python docs/build.py --check` passed. The kernel suite still reports the
two documentation link-check failures recorded in the Phase 26 handoff.
