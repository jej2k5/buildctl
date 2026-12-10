# Phase 44 handoff

Decide a debate with a note to queue an approved project lesson. View
it with `buildctl lessons pending --json`. The entry has
`source: ruling` and `decision: approved`. A ruling without a note
appears in `buildctl lessons drafts --json`.

The lesson uses the finding paths and project languages. The finding
claims and redacted final agent positions appear in its evidence.
Agent agreements create no lesson.

If the lesson write fails, buildctl warns and records
`ruling_lesson_failed` in the audit log. The decision stays recorded
and the build can resume.

Run `buildctl lessons apply` when the build allows it, then commit
and pin the lessons.
