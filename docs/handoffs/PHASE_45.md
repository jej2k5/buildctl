# Phase 45 handoff

Commit and pin lessons to send them to matching implementer and reviewer
calls. The implementer receives the title and body. The reviewer receives
the check and full lesson ID. The lesson section follows project governance.

Set `limits.max_lesson_chars` to change the default cap of 6000 characters per
call. Receipts record `lessons.delivered` and `lessons.omitted` on each
implementer and reviewer call.

Phase history records the delivered IDs in `lesson_calls` and each finding's
citation in `lesson_id`. The citation comes from a rationale that begins
with text such as `Lesson L-4.` or `Lesson S-mcpxy-12.`.
