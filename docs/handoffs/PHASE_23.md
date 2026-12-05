# Phase 23 handoff

Buildctl writes one `usage.jsonl` row for each agent call that runs. The row keeps the flat reservation and the dollars or tokens the agent reported. The five-field budget ledger stays in place.

New receipts carry reported usage alongside each call. `buildctl costs` reads the usage log and uses surviving records for phases without log entries. Pruned historical attempts are missing. Codex token counts have no dollar estimate.
