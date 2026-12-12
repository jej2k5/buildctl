# Phase 50 handoff

`buildctl lessons list` fetches project history across machines. Its
`--json` output returns a `lessons` array with one `measurement` object
per entry when history is available. After pinning, a problem counts if it
matches the evidence or cites the lesson. If the fetch fails,
`measurement` is null and `measurement_unavailable` explains why. Lesson
measurements include before and after counts, review timing, and the 60-day
flag. Practices report delivery, citation, and
overruling counts. Both report the often-overruled flag.

History with missing review timing is counted as unknown. Older debate
records without a finding-level dismissal cannot identify which citations
were overruled. New draft and promotion evidence includes hashes of the
normalized finding text so shared lessons can match without the source
project's history. Older attempt references need their source history and
can match multiple findings of the same kind.

Retirement uses the operator's pending journal and apply lock. Apply
changes local lesson status or writes a shared retirement record under
`lessons/retired/`. Commit and pin the resulting project change as usual.

Run `python scripts/run_tests.py` to check measurements and retirement.
