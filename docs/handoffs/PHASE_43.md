# Phase 43 handoff

Open Lessons in the web console or terminal UI to review drafts and the
evidence behind them. The decision panel offers approval, approval with
edited Markdown, and decline. A stale draft returns a message to review
the refreshed list.

Both screens read `buildctl lessons drafts --json` and
`buildctl lessons pending --json`. They send each decision to
`buildctl lessons decide` with the nonce from the opened draft. Edited
Markdown is passed as a temporary file. buildctl checks it and keeps the
original evidence.

Pending lessons are listed even when apply is blocked. The apply button
appears only when there are pending lessons and the CLI reports that apply
is allowed. The button runs `buildctl lessons apply --json`. After applying,
commit and pin the changes before continuing the build.
