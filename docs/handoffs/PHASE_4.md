# Phase 4 handoff

Press 4 for Phases and highlight a phase. What agents did appears below the steps. The feed shows the newest actions first and puts the record's flags above the table. Rows labeled “buildctl saw” show that label in bold.

Tab to the feed and press Enter on a row to open its full record. Scroll to read it and press Escape to return to the feed. The table fits at 80 columns and shortens long cells with an ellipsis. The feed refreshes on the terminal's two-second tick.

Both consoles read the feed labels and messages from `ui/buildctl_ui/words.py`. The terminal uses `Build.activity` and `Build.record` to read the same records as the web console.

The changelog and rebuilt manual describe the feed and its keyboard controls.

`/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` passed all 61 UI tests and 75 discovery tests. The kernel and drafts suites reported four failures and five errors because this environment denied loopback binds and nested macOS sandboxes. Run the full suite on a host that permits both. `docs/build.py --check` passed.
