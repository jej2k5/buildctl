# Phase 5 handoff

Press 4 and highlight a phase. Below What agents did, the terminal shows open findings in severity order, agent calls with local start times and elapsed time, files the agents wrote, and the latest docs writer report when documentation is on.

Tab to Files and use the arrow keys to highlight a file. Press Enter to read it in a scrollable pane. Press Escape to return to the same row. The selected phase refreshes on the terminal's two-second tick.

The terminal uses the same artifact listing as the web console and reads contents through `Build.read_artifact`. It reads the docs report through `Build.documentation`. Shared section labels and empty messages live in `ui/buildctl_ui/words.py`.

`ui/uitests/test_tui_phase_detail.py` drives the demo at 80 and 160 columns. It checks findings, call timing, activity records, file contents, keyboard navigation, live file and report updates, and the hidden Docs section when documentation is off. The manual and changelog describe the new detail.

`/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` passed all 62 UI tests and 75 discovery tests. The kernel and drafts suites report the same 12 failures and errors as the unchanged checkout. The test process cannot bind loopback sockets or start a nested macOS sandbox, and its writable temporary directory is inside the checkout. Run the full suite on a host with those capabilities and a writable temporary directory outside the checkout. The manual rebuild check and JavaScript syntax check passed.
