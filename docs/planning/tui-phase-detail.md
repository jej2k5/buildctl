# Spec: the terminal UI shows what happened in a phase

Status: captured 2026-12-03 against `271967d`. Not built.

## The problem

JJ: the terminal UI doesn't give the details of what's happening in each phase the way the web console does.

Choosing a phase in the web console opens five panels. Choosing one in the terminal UI (`ui/buildctl_ui/tui.py`, `show_phase`) shows the phase's step track and one line per agent call (kind, status, the first 12 characters of an output digest), and nothing else.

| In the web console's phase view | In the terminal UI |
|---|---|
| **What agents did:** every recorded action (time, agent, what it did, on what, exit code), each marked "buildctl saw" or "agent says", the record's flags, and the full record for any row | Missing |
| **Findings:** the phase's open findings | Missing (the Stop tab shows findings only while stopped) |
| **Agent calls:** each call with status, start time and output | Kind and status only, no time |
| **Files the agents wrote** for the phase, each readable | Missing |
| **Docs:** the documentation role's report | Missing |

The data is already there. The web console's panels come from `Build.activity`, `Build.record`, `Build.read_artifact` and `Build.documentation`, which the terminal UI already holds a `Build` for. This is view work, not new plumbing.

## What to build

Make the Phases tab's detail pane match the web console, as sections in this order:

1. **What agents did.** A table with the same columns as the web feed, newest first. Enter on a row opens the full record in a scrollable pane; Escape returns. "buildctl saw" and "agent says" use the same words as the web console (`words.py`), with "buildctl saw" visually distinct. The flags list sits above the table. When recording is off, show the same sentence the web console shows, including how to turn it on.
2. **Findings.** The phase's open findings: severity, the claim, file and line.
3. **Agent calls.** Add the start time and duration to today's lines.
4. **Files.** The files the agents wrote for the phase. Enter opens one read-only.
5. **Docs.** The documentation role's report, when documentation is on.

**While a phase is running,** the detail pane refreshes on the same tick as the rest of the terminal UI, so the feed fills in live, like the web console.

**Rules.**
- One source of words. Labels come from `words.py`, which both UIs already share, so the two never describe the same thing differently.
- Read-only. Nothing in the phase detail changes state; the actions stay where they are.
- Works at 80 columns. Long values truncate with the full value one Enter away, never wrap the table.

## Proof

- Terminal UI tests (`ui/uitests/`) that drive the Phases tab against the demo build and check each section's content matches what `/api/activity`, `/api/record`, `/api/artifact` and `/api/documentation` return for the same phase.
- `buildctl-ui tui --demo` with a phase that has records, findings, files and a docs report, checked by eye at 80 and 160 columns before merge.
