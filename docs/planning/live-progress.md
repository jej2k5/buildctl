# Spec: both UIs show a build is moving

Status: captured 2026-12-03 against `271967d`. Not built.

## The problem

JJ: when either UI is running a build, there needs to be an animation showing progress.

Today, while a phase runs:

- **Web console.** The step track marks the current step, a changed cell flashes once, and "Last output N ago" ticks when agent evidence is on. Nothing moves continuously, so a busy build and a stuck one look the same at a glance.
- **Terminal UI.** It redraws every 2 seconds (`set_interval(2.0, ...)` in `tui.py`) with fixed glyphs. Nothing moves at all.

## The honesty constraint

An animation that keeps moving while the build is hung is a lie, and buildctl's whole product is not lying about what agents did. The web console already says so in a comment: from the UI, "a long test run and a hang look the same." So motion has to be driven by a real signal, never by a timer alone.

The signals that exist today aren't enough:
- `last_output_at` comes from agent evidence, so it is missing when recording is off, and only covers agent calls, not the gate.
- The console knows a process ID only for runs it started itself. A run started with `buildctl run` in another terminal has none.
- `state.json` changes only at step boundaries, which can be many minutes apart.

## What to build

### 1. A heartbeat from the supervisor

While a build runs, the supervisor writes a heartbeat every 5 seconds to `~/.local/state/buildctl/<id>/heartbeat.json`: the time, its process ID, the phase, the step, and when the current step started. It is a separate file, not part of `state.json`, so it never touches the audited state or its hash chain. It is deleted on a clean exit.

Both UIs read it on every refresh. Freshness decides what they show:

| Heartbeat | Meaning | What both UIs show |
|---|---|---|
| Fresh (under 15 s) and the process is alive | Working | The animation runs |
| Fresh, but no agent or gate output for over 5 minutes | Alive but quiet | The animation slows, with "no output for 6m" beside it. Long test runs are normal; this says so instead of guessing |
| Stale (over 15 s), or the process is gone | Not running | The animation stops, with "buildctl stopped responding at 14:02" and the same `status` hint as a stop |
| Absent | Not running | No animation |

### 2. What moves

Same meaning in both UIs, drawn to fit each:

- **The current step pulses.** In the step track, only the step in progress animates: a slow pulse on the web, a spinner glyph in the terminal. Done steps stay still. One moving thing, so the eye goes straight to it.
- **An elapsed clock** on the current step and the phase, counting every second, both driven by the heartbeat's start times so a reload or a second UI shows the same numbers.
- **Overall progress** as counts, never a percentage or an estimated finish: "Phase 14 of 20 · step 3 of 6 (Review)". Phases vary too much for an honest estimate. A typical duration from this repo's past phases can come later, labeled as history, not a promise.
- **New activity arrives visibly.** When a new row lands in the "What agents did" feed, it slides in once. The terminal UI highlights the new row once (see `tui-phase-detail.md`).

### 3. Motion rules

- **Web.** Animate opacity and transform only. Ease out, no bounce. Under `prefers-reduced-motion`, the pulse becomes a fixed "in progress" marker and the clock still counts, matching the console's existing reduced-motion rule in `app.css`.
- **Terminal.** The spinner advances about 8 times a second on its own timer, separate from the 2-second data refresh. It stops when the heartbeat goes stale. It respects Textual's animation setting (`TEXTUAL_ANIMATIONS=none`) and draws as plain text over SSH.
- **Same words in both.** The three states (working, quiet, not running) come from `words.py`.

## Proof

- Supervisor tests: the heartbeat is written while running, stops on exit, and is deleted on a clean exit; a killed run leaves a stale heartbeat, not a fresh one.
- UI tests for both UIs: fresh, quiet, stale and absent heartbeats each produce the right state, and a stale heartbeat stops the animation.
- `buildctl-ui --demo` and `buildctl-ui tui --demo` gain a running scenario that cycles through the states, checked by eye before merge.

## Where it goes

`buildctl/supervisor/` (heartbeat writer, in the main loop), `ui/buildctl_ui/web/app.js` and `app.css` (step track, clock, feed), `ui/buildctl_ui/tui.py` (spinner timer, clock), `ui/buildctl_ui/words.py`, and the demo scenarios.
