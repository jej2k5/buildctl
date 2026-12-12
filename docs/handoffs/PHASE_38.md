# Phase 38 handoff

Call `collect_requests(git, store)` from `buildctl/supervisor/lesson_repeats.py`
while holding the project lock. It fetches through `read_project_history`
and returns the newly saved requests. A fetch failure leaves the store
untouched. Use `repeat_groups` for the same detection rule on history that
has already been fetched.

`LessonRequestStore(control_root)` keeps `requests.json` and `declined.json`
in the control folder's `lessons/` directory. Both files are keyed by group.
Each request carries the project ID, matching signatures, and the findings
and phase summaries behind the request.

Drafting can call `read_requests()` and record results with
`save_request(key, updates)`. After an operator declines, call
`decline(key, reason)`. The decline takes effect as soon as its record is
saved. A declined request stays on disk for reference and is filtered out
when drafting reads requests.
