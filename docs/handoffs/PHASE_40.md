# Phase 40 handoff

`buildctl lessons drafts --json` returns `drafts` with the request ID,
Markdown in `draft`, history evidence and a nonce bound to the request.
`buildctl lessons pending --json` returns `pending` with the final ID,
Markdown in `text`, the source draft ID and the operator note. Both
responses contain `apply_allowed` and `apply_reason`.

`decide --json` and `apply --json` return `ok` and the result on success.
A refusal exits 2 and includes `ok: false` and `reason`. Use the latest
nonce when sending a decision. A decision that has already been recorded
is refused.

`PendingLessons` keeps its journal in `lessons/pending.json` under the
control folder. The next phase can read `PendingLessons.read()["changed_at"]`
to find the last apply. The marker is saved before writing into the project
so an interrupted apply still records a possible change. An empty apply
keeps the previous marker. Applied entries keep their IDs and decision
records so approved drafts stay closed.

Apply uses `StateStore.lock_when_stopped()` and leaves checkpoint state
intact. The resume guard and checkpoint repinning belong to phase 41.
