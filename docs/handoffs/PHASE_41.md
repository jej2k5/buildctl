# Phase 41 handoff

`buildctl run` and `buildctl resume` require a pin that acknowledges the
current `lessons/pending.json` change marker. Trust initialization records
the marker in `trust.json` when the target is HEAD and the lesson folder
has no uncommitted changes. A pin of the old commit cannot acknowledge a
new apply. Shared sync can use the same guard by recording a new
`changed_at` value under the supervisor lock before writing lessons.

A lesson-only pin refreshes the waiting checkpoint with a new nonce.
The operator still approves the new tree. Completed phases, phase attempts
and spending stay in place. A merge checkpoint keeps the governance
identity under which the phase was reviewed. A change to another governed
file keeps the existing warning and checkpoint recovery path.
