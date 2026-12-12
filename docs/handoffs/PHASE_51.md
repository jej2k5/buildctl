# Phase 51 handoff

Both Lessons screens show trends, counts and retirement flags from
`buildctl lessons list --json`. A history error leaves the lesson catalog
available if the CLI can still read the entries. Suggestion errors appear
in the sharing section.

The web console reads lessons on entry, on refresh and after an action.
This keeps its background status polling from fetching lesson history.
The terminal reads lessons when you open the tab, refresh or take an action.

Sharing decisions pass the suggestion ID and its nonce to
`buildctl lessons suggestions decide`. Approval writes to the configured
shared checkout for review and commit. Retirement passes the lesson ID
and operator's reason to `buildctl lessons retire`. Apply the queued
retirement when the build allows it, then commit and pin the changes.

Run `python scripts/run_tests.py` to check both Lessons screens.
