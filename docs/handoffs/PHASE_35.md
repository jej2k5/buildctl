# Phase 35 handoff

`lesson_files.py` defines the strict lesson and practice format. Use
`parse_lesson` for pinned Git blobs, `new_lesson` for new entries and
`write_lesson` to create a file from validated bytes. The writer refuses
to overwrite an existing entry.

`lesson_layout.py` defines the project and shared repository layouts.
Use `read_project_lessons` on the trusted snapshot for delivery. It checks
the full set for duplicate IDs before it removes shared retirements.
Use `validate_shared_repository` for a shared checkout and
`project_short_name` with the project ID used by history.
`lesson_scope.py` supplies extension matching and filters active entries.

The CLI reads the working tree by default. For a fixture, pass the lesson
folder itself to `buildctl lessons list --repo PATH`. Trust initialization
validates the committed folder and preserves its lesson bytes.
