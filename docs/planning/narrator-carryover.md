# Spec: what buildctl-drafts takes from Narrative Compiler

Status: captured 2026-12-02 against `1424011`, before Narrative Compiler (`jej2k5/narrative-compiler`, last commit `3907bf2`) is archived. Not built.

Narrative Compiler set out to turn a repository into a story where every factual beat cites the source. Its V2 (phases 50 to 65) built a full pipeline: source map, truth model, candidate theses, falsification, story arcs, a narrative core, voice diagnostics, a blind benchmark and a narrated player. It never shipped. Its release gate still reports FAILED because the benchmark was never run, and the operator's verdict on its first real story, about buildctl, was "needs material rewrite": still robotic, wrong structure, weak examples, missing the insight.

buildctl-drafts now does the job that mattered in practice: writing about a finished build, with every claim checked against a commit, a file line, a changelog line or a finding. It hits the same wall Narrative Compiler hit. On 2026-11-25 its claims were all correctly sourced and the copy was still full of build vocabulary. A claim checker proves sourcing, not that a reader wants to read it.

This spec keeps the parts of Narrative Compiler that address that wall, or that close a gap drafts already has, and drops the rest.

## Carry over, in build order

### 1. A check for sentence shapes, not just words

**The problem.** Drafts' voice lint bans phrases and caps length. Narrative Compiler's buildctl narration passed a word lint and was still called "very robotic" and "a ton of AI slop". The slop was in sentence shapes:

- **Dramatic fragments:** "One honest limit."
- **Contrast pairs:** "The verdict doesn't decide. The findings do."
- **A quotable closing line** on most sections.
- **An opening fragment that answers the title:** "Not quite."
- **Labels read like a spec:** "Clone: ... Implement: ..."

**What to take.** `narrator/v2/core.py` (`voice_findings`, `shape_density`) detects all five. It reports them as judgment findings, never as hard failures, plus a density per section and across the draft. Thresholds are in `assessment-thresholds.json`: at most half the sentences in a section, and a quarter across the whole text.

**Port it calibrated.** The first version scored backwards: a human rewrite scored worse than the robotic text, because a short verb list made "buildctl won't let it." count as a fragment. The shipped heuristics lean toward calling a sentence complete. Port them with the regression examples from the pilot as tests.

**Where it goes.** `drafts/buildctl_drafts/checks.py`, as a new `## Voice` section in the draft's report. A draft over the density limit is flagged, not blocked or regenerated.

### 2. Ask the operator for the angle in their own words

**The problem.** Narrative Compiler's multiple-choice "most important idea" options anchored the operator on the docs' own phrase, "governed autonomy". Asked openly, the answer was "I call it my agent software building harness", which none of its four candidate theses had. The real story (a harness the operator used to build the tool itself, failures included) lived outside the repo, so a pipeline that read only the repo couldn't find it.

**What to take.**
- An optional, open-ended `angle` input per draft: what should a reader think or feel afterwards, in the operator's words.
- Never offered as choices.
- Kept outside the evidence. The writer uses it to frame the draft; it can't back a claim.

`narrator/v2/discovery.py` keeps author context separate from the evidence graph the same way.

**Where it goes.** `buildctl-drafts make --angle "..."`, and a text box in the console's drafts view. It is stored with the draft so a regeneration keeps it.

### 3. Challenge the draft's main claim before the operator reads it

**The problem.** Drafts checks that each claim has a source. It does not check whether the draft's headline claim overreaches, or whether the build's own records contradict it.

**What to take**, from `narrator/v2/falsification.py`. Two cheap checks, both reported for a person to judge:

- **Overreaching wording in the title and claims.** "All", "always", "never", "every", "guarantees" read as overgeneralization. "Ensures", "prevents", "causes", "leads to" read as unearned causation. The check only flags; the wording doesn't decide the verdict.
- **Contrary records.** List open findings, debt findings and recorded known limits that touch a claim's cited file or phase. A draft that says "every check passed first try" while a finding is open on that phase gets the finding printed next to the claim.

**Where it goes.** `checks.py`, beside the claims ledger. Leave out Narrative Compiler's full truth graph and thesis ranking: drafts already has the build's findings and known limits, which are the contrary evidence that matters here.

### 4. Approval the writer can't fake

**The problem.** Narrative Compiler carried an open security finding: an `--human-attested` flag let an agent claim a human had approved. Drafts has the same gap in its CLI. `buildctl-drafts approve` records `{"at", "event", "draft"}` with no actor and no digest of the approved text, and any process with a shell can run it. The console path already refuses a draft rewritten since it was shown, and asks the operator to type its prefix.

**What to take.** The rule from `narrator/v2/approval.py`, "explicit human attestations, never inferred from a preview", applied to the CLI:
- Bind the approval to the digest of the exact rendered draft.
- Require a terminal confirmation that an agent driving the command can't satisfy, the same pattern as `trust init --confirm`.
- Record who approved it.

**Where it goes.** `drafts/buildctl_drafts/store.py` and `__main__.py`.

### 5. Notice when an approved draft goes stale

**The problem.** A draft is checked once, at the milestone's commit. After later phases, nothing says which of its claims no longer match the code.

**What to take**, from `narrator/v2/source_map.py`, `verify.py` and `update.py`:
- Each cited passage gets a digest of the exact lines it quotes.
- `buildctl-drafts verify` re-reads them at HEAD. It exits nonzero and names each claim whose lines changed or vanished. It rewrites nothing.

Narrative Compiler's product thesis was exactly this command for its own output.

**Where it goes.** The claims ledger gains a digest column, and a new `verify` subcommand. The console shows "N claims changed since approval" on approved drafts. The documentation role's stale-claim work (`docs-and-drafts.md`, part 1) can reuse the same receipt format later.

### 6. Prove drafts beats a plain prompt

**The problem.** There is no evidence that the drafts pipeline writes better than handing the same build to an agent with a plain prompt. Narrative Compiler built the harness for this and never ran it, which is why it never shipped.

**What to take**, from `narrator/v2/editorial.py` and `benchmark.py`:
- A blind comparison over saved outputs: the same milestone written by drafts and by a plain agent, with labels hidden.
- Scored by the operator on a short rubric. The rubric in `assessment-thresholds.json` has eleven dimensions; keep the five it marks critical: evidence strength, challenge survival, caveat discipline, unsupported inference risk and prose voice.
- No model runs inside the harness, so it costs nothing to score.

**Where it goes.** A script under `drafts/`, used once per voice change. Run it before claiming drafts writes better than a plain agent, in a launch post or anywhere else.

### 7. Spoken narration for recorded demos, with Kokoro-82M

**The problem.** `buildctl-drafts record` captures frames and a GIF with no sound. Narrative Compiler's player only offered the browser's built-in text-to-speech, which sounds different on every machine, and its `docs/journeys.md` left "Voice (TTS)" as an open pick.

**What to use.** Kokoro-82M as the speech model:
- Open weights under Apache 2.0, small enough to run on a laptop CPU, so a demo needs no paid service and sends nothing out.
- One fixed voice, named in the demo's scenario file, so every demo sounds the same.
- The weights are downloaded once by the operator and pinned by digest. The recording sandbox stays offline and refuses weights that don't match the pin.

**How it fits.**
- Each scenario step gains an optional `say` line. The narration script is the approved draft's text, so it went through the claim checks and the voice checks above; nothing is spoken that wasn't approved.
- The recorder renders each line with Kokoro, times the step to the audio's length, and muxes the audio into an MP4 next to the GIF with ffmpeg, which it already uses.
- The same lines also go on screen as captions. Text on screen stays the default (operator decision, 2026-11-27); speech is added on top, not instead.

**Where it goes.** `drafts/buildctl_drafts/recorder.py` and the scenario format, behind an optional extra (`buildctl-drafts[voice]`) so the base install doesn't pull a speech model.

## Leave behind

- **The truth model, candidate theses, story arcs and narrative core.** It's a large editorial pipeline that produced robotic prose anyway. Drafts' single writer, with the checks above, covers the same ground at a fraction of the cost.
- **The narrated journey player, its browser text-to-speech, and figure generation.** The recorded demos already produce the video; item 7 gives them a voice.
- **Market evidence** (`market.py`). It is outside the build's records, and drafts cites only those.
- **Narrating an arbitrary repo or folder.** Drafts writes about a buildctl milestone. If explaining any repo becomes a need, revisit it then. The archived repo keeps the code.
- **The V1 workflow** and the `narrator-journeys` skill.

## Open question

The fix Narrative Compiler expected to be decisive was never built: the operator's real writing (a spoken transcript preferred) as samples in the voice file, plus a second agent that rereads each draft against those samples. Items 1 and 2 above help, but they detect and frame; they don't teach the writer how the operator sounds. This is about the writing voice, not the spoken one in item 7. Should a `## Samples` section and a reread pass be item 8, once the operator supplies samples?
