# Phase 33: Reported build costs

`buildctl costs --json` returns call counts, flat charges, agent-reported dollars, and token counts by CLI. It includes build totals, UTC daily totals when available, and cost notices. The text command uses the same calculations and keeps its existing output.

Both consoles run the cost command for the Phases columns and the Progress spending list. Reported shows “not reported” when no call supplied dollars and adds “partial” when some calls supplied dollars. The budget display still tracks the amount charged against the cap.

The JSON report uses `null` for missing dollar amounts. Daily totals are unavailable when the report falls back to agent records because some attempts may have been pruned. The report carries the existing warning in that case.

`--details` adds the records used for per-call specialist displays, phase spending approvals, and release draft charges. These sections get cost data through the CLI too.

The console chapter and its generated page describe the columns. The test runner covers JSON output, recovery notices, and rendering in both consoles.
