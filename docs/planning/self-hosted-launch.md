# Spec: buildctl writes its own demos, posts and release notes

Status: captured 2026-12-03 against `271967d`. Not built. Depends on items in `narrator-carryover.md` and `live-progress.md`.

## The goal

JJ: use buildctl to create the demos, posts and release notes for buildctl itself. The demo uses the captions and spoken narration from the roadmap.

The point is the claim it earns. "buildctl built this release, reviewed it and wrote it up, and here are the receipts" is a stronger launch than any copy about buildctl. It also makes buildctl its own first customer for drafts, so every rough edge shows up here before a user sees it.

## What stands in the way today

1. **buildctl isn't a governed repo.** It has no `build.yaml` and was never pinned. `buildctl-drafts` refuses a repo that isn't trusted (`context.py`: "the build is not trusted ... Run buildctl trust init first").
2. **The supervisor would change under itself.** On JJ's Mac, `/opt/homebrew/bin/buildctl` runs from a virtualenv whose `buildctl` package is the working copy at `~/Code/buildctl` (an editable install). If buildctl governed its own repo from that install, a phase editing `buildctl/supervisor/` would be editing the running supervisor. The kernel check would catch it and stop, but nothing could ever run.
3. **Its history has thin evidence.** buildctl was built in hand-run sessions and pull requests, not phases. Drafts can write about a commit range (`--since`), but its strongest claims come from phase receipts, findings and known limits, which buildctl's own past doesn't have.
4. **No changelog and no tags.** There is no `CHANGELOG.md` and no Git tag, not even for 0.2.0, so a release has no clean start and end, and the release notes have no changelog lines to cite.

## The plan

### 1. Two copies: the supervisor and the patient

- The supervisor runs from a pinned, non-editable install: `uv tool install git+https://github.com/jej2k5/buildctl.git@v0.2.0` (or the latest tag), in its own tool environment.
- The repo at `~/Code/buildctl` is only the thing being built. Phases change it; they never change the running supervisor.
- After a release merges, JJ upgrades the supervisor to the new tag and re-pins (`trust init`), the same as any other governed repo after a kernel change.
- The editable install stays available for hand development, under a different command name or virtualenv, so the two can't be confused.

### 2. Govern buildctl with buildctl

- Add `build.yaml` with phases taken from this roadmap. The first candidates are already specified and small: the generated-file check (`large-changes.md` item 1), terminal phase detail (`tui-phase-detail.md`) and live progress (`live-progress.md`).
- Declare the manual page as generated (`docs/build.py` writes `ui/buildctl_ui/web/docs/index.html`). It's the first real user of the generated-file check, built by the check's own phase.
- Name a milestone for the release, for example `0.3.0`, covering those phases.
- JJ pins it with `trust init`, as with every repo.

### 3. Give the release clean edges

- Tag `v0.2.0` at the 0.2.0 merge (`2bcf068`) so releases have a start.
- Start `CHANGELOG.md` with 0.2.0 and an Unreleased section. Each phase adds its own line, so the changelog grows with the evidence instead of being written at the end.

### 4. A demo of buildctl, on fictional data

The console already has synthetic builds (`buildctl-ui --demo`, with scenarios `blocked`, `running`, `debate`, `ruling`, `docs`, `drafts` and more). The demo needs no real project, no credentials and no network.

- Commit a demo config: the product start command is the console on a demo scenario, loopback only, the same isolation `buildctl-drafts record` already applies.
- Commit one scenario that tells the story in about a minute: a build running with live progress, a review finding, the stop and decision, the commit with its receipt, and the release draft with every claim checked.
- Each step carries an optional `say` line (narration, `narrator-carryover.md` item 7). Every line also shows on screen as a caption, so the demo works muted. Text on screen stays the default; the Kokoro-82M voice is added on top.
- The narration lines come from the approved release draft, so nothing is spoken that hasn't passed the claim checks.

### 5. Write the material

`buildctl-drafts make --milestone 0.3.0` writes:
- **Release notes:** every claim backed by a commit, a phase receipt, a changelog line or a finding.
- **The LinkedIn post:** in JJ's voice from `~/.config/buildctl/voice.md`, held to the voice rules there (no em dashes, real numbers first, no overclaims), plus the sentence-shape check once it exists (`narrator-carryover.md` item 1).
- **The demo script:** the narration and caption lines for step 4.

Then `buildctl-drafts record --milestone 0.3.0` films the demo, with captions and narration.

### 6. JJ approves and publishes

- JJ approves each draft (with the hardened approval from `narrator-carryover.md` item 4, once built).
- Publishing stays JJ's act. Nothing here posts to LinkedIn, GitHub Releases or anywhere else on its own.
- The write-up states its real numbers: phases, attempts, findings raised and fixed, and dollars spent, all from the build's own records.

## Build order

1. Two copies (step 1). Nothing else is safe without it.
2. Tag and changelog (step 3). Free, and gives the release edges.
3. `build.yaml` and the first phases (step 2). JJ pins.
4. Narration and captions (`narrator-carryover.md` item 7) and live progress, built as phases of this same build, so the demo shows features that were themselves built under buildctl.
5. Demo config and scenario (step 4).
6. Drafts, recording, approval (steps 5 and 6).

## Open questions

- Which milestone first? 0.3.0 with the three small UI and gate items is the smallest honest release.
- Does the voiceover go in the first demo, or does the first demo ship captions only while Kokoro is proven? The plan above assumes both, per JJ.
- Should the post say "built with itself" outright? Only if every phase in the milestone actually ran under buildctl; a single hand-made fix in the range would make it untrue. Drafts' claim check should enforce this.
