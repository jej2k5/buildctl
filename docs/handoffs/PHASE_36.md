# Phase 36 handoff

`buildctl/supervisor/project_history.py` writes one JSON file at
`phase-N/attempt-A.json` on `refs/buildctl/history/<machine id>`. If
another clone already used that path, the new path includes a hash of
the attempt's start time. Use `project_identity` for the project ID
and `make_entry`
for the field allowlist and redaction. `HistoryRef.append` can write an
entry locally. It leaves an existing attempt intact.

The supervisor collects validated findings and keeps each side's last
debate argument. It saves the implementer's latest summary for that
attempt. A fix round counts once buildctl starts the paid call.
`next_attempt_fix` links the same project, machine and phase across
consecutive attempts. It requires the next review to mark the same
claim and path resolved. It returns that attempt's summary.

Approval and debate waits, unsettled calls and committed phases waiting
for publication keep the same attempt open. buildctl writes the entry
when the attempt completes, stops permanently or is discarded.
Phase and receipt publication uses Git's atomic push support. After it
succeeds, buildctl fetches the machine's history and tries a separate
fast-forward push. A history error is logged as `history_write_failed`.
