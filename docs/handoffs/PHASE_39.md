# Phase 39 handoff

Set `lessons.draft.command` and `lessons.draft.cost_usd` in the pinned
`build.yaml` to enable drafting. Trust initialization pins the Claude
executable. Drafting uses the reviewer's sign-in and sandbox policy.

`draft_pending` runs under the supervisor lock after phase publication and
from `buildctl lessons draft`. The MVP checkpoint takes precedence. Drafting
reuses repeat detection from phase 38. A budget skip leaves the request
pending and records a notice in the audit log. The ledger keeps the
reservation and adds any higher cost reported by Claude.

Read drafts with `LessonRequestStore.read_requests()`. A successful
request has `draft_status: drafted` and a `draft` string with the validated
Markdown file. The ID `L-0`, date and scope are provisional. The draft
remains in the control folder for operator review. The store keeps
`discarded` for calls that returned no usable draft. The request and agent
call records track failed and interrupted calls. Run `buildctl lessons draft`
to retry those calls with a new reservation.
