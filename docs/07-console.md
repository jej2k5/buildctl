## The console {#console}

`buildctl-ui` is an optional companion: a local web console and a terminal UI over the same build. It lives in `ui/` as its own package, so editing it never changes what `trust init` pins.

```sh
buildctl-ui          # the web console, for the repository you are in
buildctl-ui tui      # the same in the terminal
```

Flags: `--port <n>` picks the web console's port on 127.0.0.1 (default any free port), `--no-open` prints the link instead of opening a browser, and `--demo [SCENARIO]` opens a synthetic build: `blocked` (the default), `checkpoint`, `ceiling`, `unknown`, `running`, `debate`, `docs`, `drafts` or `fresh`. See [Look around first](#demo). `--session NAME` opens a discovery draft, in the web console only; `tui` refuses it.

Both UIs run CLI actions in isolated Python processes with a working folder outside the governed repository. They use the same `buildctl` package as the UI and look up optional `buildctl-drafts` and `buildctl-discover` packages in the UI's Python installation. They keep `BUILDCTL_STATE_DIR` and pass through settings the commands need, such as configured role credentials.

If the UI itself loads `buildctl` from the governed repository, both surfaces show a warning about pins and approvals using the wrong version. Start the installed UI from another folder and pass `--repo <path>` to work on the same repository.

### What it shows {#console-views}

| View | What it is for |
|---|---|
| Plan | The roadmap in plain words: one sentence on where the build stands, what waits on you, the phase track, each phase with its outcome, each checkpoint with what you do there, and the accepted risks and decisions. A long cleared run folds into one row. |
| Progress | The phase track, the agent call running now with what it has reported and how long it has been quiet, spending by phase, and what you can do now. From `buildctl costs --json`, Flat sums the charges reserved for calls and Reported sums the dollars agents supplied. The view shows build totals, UTC daily totals when available, and cost notices. |
| Stop | Why the build stopped in a plain sentence, with the stop code after it. What happened (what agents did, findings, agent calls, tests, the files the agents wrote, and a [debate](#debates) turn by turn), and only the actions buildctl will accept right now. At [DEBATE_AWAITING_DECISION](#DEBATE_AWAITING_DECISION), Decide the debate takes your ruling. |
| Phases | Every phase with its attempts, reviews, fixes, debates, Flat and Reported costs, and its feed of [what agents did](#evidence). Selecting a row opens that part of the full record. The Flat column shows charges reserved for calls. The Reported column shows dollars agents supplied. Both come from `buildctl costs --json`. Reported says “not reported” when no call supplied dollars and “partial” when only some did. |
| History | The history log, newest first, filterable by phase and event. Each entry is chained to the one before, so any edit to the log shows. |
| Setup | Readiness in the order buildctl checks it, pinning a commit and checking the sandbox, and the build's [skills](#skills). |
| Lessons | Review [lesson drafts](#approve-lesson-drafts) with their evidence. Approve, edit or decline drafts, and apply pending lessons when buildctl allows it. |

Keys `1` to `6` switch views in both surfaces in sidebar order. In the web console, `7` opens Release drafts and `8` opens Lessons. In the terminal UI, `7` opens Lessons. Both open on the Plan. The web console opens on Setup instead while the build has no state. The sidebar's Manual link opens this manual, and each stop code in the Stop view links to its entry here.

In the terminal UI, press 4 for Phases and highlight a phase. What agents did appears below its steps, with the newest actions first and any flags above the feed. Tab to the feed, use the arrow keys to highlight a row, and press Enter to read its full record. Press Escape to return to the feed. Below it are open findings, agent calls with start times and durations, and files the agents wrote. Tab to Files, choose a file with the arrow keys, and press Enter to read it. Press Escape to return to the list. The detail refreshes while the phase runs.

The web console pulses the current step while the supervisor sends a heartbeat. After five minutes without agent or test output, the pulse slows and the step shows how long it has been quiet. If the heartbeat goes stale or the process exits, the pulse stops. The console shows the time of the last heartbeat when available and points to `buildctl status`. With no heartbeat file, the console shows no pulse.

The step track shows counts such as "Phase 14 of 20 · step 3 of 5 (Docs)" and clocks for the phase attempt and current step. The clocks use the build's recorded times, so reloading the page keeps the elapsed time. A new row in What agents did slides in once. With reduced motion enabled, the step shows a fixed marker and the clocks keep counting. Open `buildctl-ui --demo running` to see all four heartbeat states in order, 20 seconds each.

You can close the terminal UI while it is refreshing.

In the terminal UI, press 2 for Progress. It shows the same counts, elapsed clocks, and heartbeat messages. The current step has a text spinner that slows when output goes quiet and stops when the heartbeat goes stale. Set `TEXTUAL_ANIMATIONS=none` for a fixed marker while the clocks keep counting. In Phases, new rows in What agents did are highlighted once. Run `buildctl-ui tui --demo running` to see the four heartbeat states.

The recordings in this chapter were made with buildctl-drafts' [recorder](#demos) from the console's demo builds, in `docs/demo/`, sandboxed with loopback only.

![A stop: the plan names what waits on you, the Stop view says what happened and what to do, the findings, and only the actions buildctl accepts.](media/stop.gif)

The current agent call, the Stop view and each phase's detail show the phase's steps: Implement, Tests, Docs when [documentation](#documentation) is on, Review and Commit, each with its signal shape and what it took. The step where the build stopped is marked, and a docs writer sent back is counted there ("pass 2 of 4 · 1 send-back"). A phase with `documentation: false` shows its Docs step as off. When documentation is on, a Docs tab shows what the docs writer said it did, each docs file's change as a diff, and the docs checks. On [DOC_SCOPE_VIOLATION](#DOC_SCOPE_VIOLATION) it opens first, leading with the files outside the docs folders. Setup lists the documentation settings, and the Phases table counts docs passes. The terminal Phases view shows the docs writer's latest report when documentation is on for that phase.

Setup's Skills section picks the build's [skills](#skills) from the ones installed on this machine (`~/.claude/skills`, `~/.codex/skills` and `~/.agents/skills`; each CLI's bundled skills are left out, since they ship inside the pinned agent program). Add copies a skill into `skills/<name>/` and declares it in `build.yaml`, with a checkbox per role and its large files left out by default. A skill already in the build shows who gets it, whether its installed copy has moved on (with a button to copy it in again), and whether it is in the pinned commit yet. The reviewer box is disabled for a skill that runs shell commands as it loads. The console edits only your working tree: it never commits or pins, and a caution line lists what changed until you commit and pin the commit. The Skills section is web only.

![A docs writer out of bounds: the step track stops at Docs, the Docs tab leads with the file outside the docs folders, and each docs change opens to its diff.](media/docs.gif)

The Plan view reads `docs/ROADMAP.md`, `docs/DISCOVERY_DECISIONS.md` and `docs/DISCOVERY_RISKS.md` at the commit `trust init` pinned, so an agent can't rewrite your summary of its own phase. The plain lines are optional: a phase's outcome is the indented line under it in `docs/ROADMAP.md`, and a checkpoint's instruction is a line such as `Before phase 6, the operator: Send a real webhook.` buildctl-discover writes both when the interview gives a phase an outcome and a checkpoint a note.

When a phase picks specialists, Plan lists their names and why they were picked. Open a name in the specialist roster to read its brief. Phase details show assigned reviewers by file, specialist labels on findings and activity, and any reviews carried forward from an earlier round.

For phases with specialists or a spending limit, Agent calls shows the flat reservation alongside what the agent says it used. It shows dollars when the agent reports them, or token counts when available. The phase total includes charges above the flat reservation. When a limit is set, the detail shows how much is left and any extra spending approved. Use the Stop view to approve more at [PHASE_COST_LIMIT](#PHASE_COST_LIMIT).

### Drafts in the console {#console-drafts}

Release drafts (key 7) shows what [buildctl-drafts](#drafts) wrote, one run at a time. Each draft is a tab, marked by its state: a caution diamond while it waits for you, a danger square if it failed a check, a clear circle once approved. A draft you discard leaves the tabs and is listed under them. The list of claims sits at the left, with any unbacked claim first and why it failed; open a claim to see the text it quotes. The draft reads at the right, and your decision comes after its last line.

![Release drafts: a draft whose claims all cite a source, one that failed a check with its unbacked claim first, what you are signing, and the paid action waiting on its conditions.](media/drafts.gif)

Approving is signed: the checks prove each claim cites a source that exists, not that the source supports it, and that read is yours. **Review and sign** shows what you are signing, lists any check the draft failed, and asks for the first 7 characters of the draft's digest. If the draft changed since the page showed it, the console refuses. Discard records without a signature. Neither one posts anything.

**Write drafts** starts a paid run. It is available when the same things hold that `buildctl-drafts make` checks: the package is installed in the console's Python, the build has a pinned commit, the sandbox was checked in the last 24 hours, a milestone is complete, and the run fits today's cap counting both the build's spend and earlier drafts. It names the most it can cost (about $2 per draft, each may be rewritten once), asks you to type the milestone's name, and keeps running in the background.

### Watching a discovery draft {#console-discovery}

`buildctl-ui --session NAME` opens a buildctl-discover session before it is finalized, read-only, in the web console. The sidebar shows only the Plan, and the bar says DRAFT. The page shows what `buildctl-discover check` still counts against the draft: your open calls, open review findings and other failures. It also shows the proposed phases with their outcome lines, the checkpoint notes, the decisions so far, and a feed of what the interviewer records, newest first, refreshing every two seconds. It ends on the next command to run, `buildctl-discover --session NAME check` while the check fails and `buildctl-discover --session NAME finalize --confirm <digest>` once it passes. The console never finalizes, accepts a risk or answers a call: those stay terminal acts. Nothing in a draft is pinned until it is finalized and you pin its commit.

### What you can do, and when {#levers}

Every action has a fixed number and a list of what must be true for it to be available. A condition that isn't true yet is marked, and the action says "Not available until this is true". The numbers never move: Start is 01, Approve checkpoint is 04, Retry is 05, and so on, in both surfaces. The conditions come from buildctl itself, so the console never offers an action buildctl would refuse.

### Typing the evidence {#ceremony}

Approving a checkpoint, pinning a commit, allowing one extra try, rejecting a phase, and keeping or re-running an unfinished agent call all ask you to type what you looked at: the first 7 characters of the tree hash for an approval, the first 12 characters of the commit to pin, the phase number for an extra try or a reject, the call's kind for an unfinished call. The console sends the one-time code it showed you, so if the build moved on since the page loaded, buildctl refuses. A signed action leaves a receipt on screen.

![A checkpoint: the phase track waits for you, the Stop view holds the approval, and signing asks for the tree hash you looked at.](media/checkpoint.gif)

### Runs outlive the console {#detached}

Start keeps running in the background. Closing the console never stops a build.

### Security {#console-security}

The web console listens on 127.0.0.1 only. Every request needs the token in the link `buildctl-ui` prints, reads included, because the state holds the one-time codes for pending approvals. The Host header must name the console, and state changes must be JSON from the console's own origin.
