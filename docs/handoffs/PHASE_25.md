# Phase 25 handoff

Specialist reviews in a round share the same prompt prefix up through the phase brief, change outline and architecture context. `usage.jsonl` records the UTF-8 prompt size for each one-shot review.

Set `roles.reviewer.disable_prompt_cache` to `true` to pass `DISABLE_PROMPT_CACHING=1` to Claude Code review calls. The setting defaults to false. Validation refuses it for other review CLIs. [Claude Code environment variables](https://code.claude.com/docs/en/env-vars)

Buildctl checks the estimated cost of all planned calls in the round against both spending caps before launching reviews. `buildctl status` shows `review_estimate_usd` and `review_estimate_attempt` after routing. Rates come from `operation_cost_usd`.

On a fix round, buildctl reuses accepted assignment reports from the same phase attempt when the routed evidence matches and the reviewer has no blocking finding. It validates the report against the current coverage and keeps the existing finding records. The receipt's routing entry records `reviewed` or `carried_over` and the original `source_review`. A new phase attempt starts with fresh reviews. Every round checks coverage and runs the combining review. A phase without picks runs the full generalist review again.

The tests use fake agents. Actual cache hits and savings are for the Phase 27 benchmark.

All five Phase 25 tests passed through `scripts/run_tests.py` in gate mode. Two existing documentation tests failed because their temporary Markdown files landed under `.factory-runtime`, which the link checker skips. The sandbox also denied loopback binds for the draft recorder tests. The generated manual passed `docs/build.py --check`.
