# Phase 26 handoff

Both consoles show specialist picks and their reasons in Plan. The roster opens each brief in one step. Phase detail shows the latest review's file assignments and which reviews carried forward. Findings, activity and call timings include specialist names. Combining reviews have their own call label.

Agent calls pair the flat reservation with the usage the agent reported. The shared model reads the usage log and falls back to receipts for sealed calls. It reads phase charges from the budget ledger, including reported top-ups. When a phase limit is set, the detail shows the effective limit, extra spending approved and the amount left.

On a `PHASE_COST_LIMIT` stop, use Approve more spending and enter the extra dollars. The console sends `buildctl retry --extra-phase-cost-usd <amount> --nonce <n>` through the existing approval flow. The CLI records the grant. Start runs the phase again.

All 80 UI tests passed through `scripts/run_tests.py` in gate mode. The specialist tests cover the shared model, receipt fallback, the grant command, both renderers and the 80-column terminal layout. The generated manual passed `python docs/build.py --check`.

The link checker skips `.factory-runtime`, where the sandbox places this run's temporary Markdown. Two existing documentation tests fail for that reason. The repository-resolution test also finds the checkout above its temporary directory in a run without a Git ceiling.
