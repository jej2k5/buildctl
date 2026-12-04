# Specialist review benchmark

Run from the buildctl source checkout. Install a buildctl release with specialist
reviews and usage logging. Put Claude Code and Git on PATH. Use a host that
passes `buildctl isolation verify`. Set `ANTHROPIC_API_KEY` through your usual
credential setup. Choose a writable temporary directory outside the checkout
and your home folder if the system default is unavailable.

```sh
python scripts/benchmark_specialists.py --spend
```

Pass `--buildctl /path/to/buildctl` to choose an installed executable. The script
prints the expected cost before starting. The default fixture plans 11 Claude
Code calls. At $5 per call the estimate is $55. The $5 comes from past reviews
of much larger changes, so use it as a planning estimate. The estimate is
independent of the report's cost figures.

The script creates three fresh local repositories and control roots under the
temporary directory printed at startup. Each repository starts from `base/`.
A network-disabled local command copies the files from `change/` into the phase
workspace. Git publication is off. The script uses the first review round and
allows no fix rounds. A buildctl stop after a valid review can still produce a
score. The benchmark stops if it cannot verify a complete review round.

The generalist runs with the default cache setting. The other two runs use
the same four specialist briefs and combining review. One run keeps the
default cache setting. The other sets `roles.reviewer.disable_prompt_cache`.
All paid calls use Claude Code. The fixture's local implementation uses no
Codex tokens.

Open `report.md` in the printed directory. It lists unique seeded bugs caught,
false findings, agent-reported dollars, dollars per bug caught and Codex token
counts when available. Dollars come from each run's `control/usage.jsonl`.
A partial dollar total is labelled. The report omits the ratio when any call
did not report dollars or when the review caught zero bugs.

The automatic score matches a finding's file, line and diagnosis terms to
`answer_key.json`. Each seeded bug counts once. Unmatched findings count as
false findings for the score. Reviewers can use different wording or cite a
different line for a real bug, so check the raw findings before drawing a
conclusion. Each arm keeps its raw first-round `REVIEW_RESULT-1.json`, usage
log, CLI log and match summary. Remove the printed directory when you no
longer need those files.
