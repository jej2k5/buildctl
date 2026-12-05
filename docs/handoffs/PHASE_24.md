# Phase 24 handoff

Buildctl records one `reported_topup` entry when a call reports a cost above its flat reservation. The entry keeps the existing five-field cost ledger format. An overage still counts toward the daily cap.

`limits.max_phase_cost_usd` caps reservations across all attempts of a phase. At `PHASE_COST_LIMIT`, use the nonce in `buildctl status` with `buildctl retry --extra-phase-cost-usd <amount> --nonce <nonce>`. The grant raises the spending cap for that phase and leaves a record in the audit log. Retry starts a fresh attempt.

`buildctl status` shows phase charges and remaining funds when capped. Both `status` and `costs` report the five-call average when it exceeds twice the flat rate. The manual covers these changes.

The six new tests passed through `scripts/run_tests.py`. Two documentation-link tests also failed on the unchanged checkout because the workspace test directory sits under `.factory-runtime`, which the link checker skips. The generated manual passed `docs/build.py --check`.
