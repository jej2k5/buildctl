# Phase 37 handoff

`read_project_history` in `buildctl/supervisor/history_read.py` fetches and reads history for one project. Use it for drafting and measuring history in later phases. It reads local and fetched machine references and checks each entry against the project ID and reference name. The history listing warns and uses refs already in the repository if the fetch fails.

`fetch_history` in `buildctl/supervisor/history_fetch.py` uses `safe_fetch` to validate the remote address and fetch into `refs/buildctl/history-remote/`. The fetch leaves machine-owned references intact. Before pushing, the phase writer fast-forwards its own reference when possible and combines the two histories if they have diverged.

Backfill uses `StateStore.lock_when_stopped` for the current folder. Use this lock for later operator commands that require a stopped build. Backfill reads saved copies without taking their locks and reports unreadable copies. It uses historical dates and recovers artifact content when it matches the digest in state. It uses the existing entry writer and redaction. It skips covered phases and leaves new history local.
