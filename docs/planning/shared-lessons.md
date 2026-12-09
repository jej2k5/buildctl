# Spec: a shared lessons repository that shapes future builds

Status: drafted 2026-12-03, filed 2026-12-04. Reworked in discovery on 2026-12-09 and set up as milestone 0.5.0, phases 35 to 52. **Where the decisions at the end of this file differ from the original draft above them, the decisions win.**

## The goal

JJ: one shared repository, across every project, that records best practices and design decisions so they shape future builds.

Lessons today die in the project that learned them. MCPxy phase 7 stalled on a 212 KB file. Wyrit's prompts carry a hand-pasted "write every file as a regular file, buildctl refuses symlinks". Hundreds of findings and debate rulings sit in each build's state, and the same kinds recur. Each repo's decision file never reaches the next project.

The repository's job is to carry a lesson from one build into the next, not to teach agents generic engineering they already know.

## Rules that make it trustworthy

1. **Agents never write lessons.** An agent that could add a rule could loosen its own constraints. Entries are drafted by buildctl or an agent, approved by the operator, and committed by the operator.
2. **Every entry cites evidence.** The project, phase, finding (`claim_key`), ruling or incident that produced it, with dates. An entry without evidence is an opinion and is refused.
3. **Pinned per build.** A build uses an exact commit of the shared repo, copied into its own repository and pinned by `trust init`, like skills today. Updating lessons in one project never changes another project's running build.
4. **Scoped by stack and role.** A Python migration lesson never reaches a TypeScript UI build or the wrong agent.
5. **Retired when it stops paying.** Each entry is measured, and one whose class of problem has stopped recurring, or that keeps producing noise, is retired, not left to rot.

## The repository

A separate Git repository that each project names in its own build settings, for example `github.com/your-org/buildctl-lessons`. One Markdown file per entry:

```markdown
---
id: L-014
title: Keep each new hand-written file under the review limit
status: active            # active | retired
applies_to:
  stacks: [any]           # python, typescript, react, sql, ...
  paths: ["**"]
  roles: [implementer, reviewer]   # discover, implementer, reviewer, specialist:<name>
decided: 2026-11-25 by JJ
evidence:
  - project: mcpxy
    phase: 7
    kind: stop
    ref: UNREVIEWABLE_DELTA on src/mcpxy_proxy/server.py (212 KB)
check: A new file over limits.max_review_file_bytes is a finding.
---
Why it matters and what to do instead, in plain words, in a few lines.
```

`check` is what a reviewer looks for, so a lesson becomes something the review can enforce, not just advice.

## Getting lessons into a build

- `build.yaml` gains `lessons: {source: <git url>, commit: <sha>, stacks: [...]}`.
- `buildctl lessons sync` copies the matching active entries into `lessons/` in the project and records the source and commit, the same pattern as `buildctl skills add` and `skills sync`. Committing and `trust init` make them live. `buildctl lessons status` says when the shared repo has moved on.
- At run time, buildctl hands each role only the entries whose `roles`, `stacks` and `paths` match what that call touches:
  - **Discovery** gets them when drafting a roadmap, so known traps shape the phases before any code exists.
  - **The implementer** gets the matching entries as standing instructions.
  - **The reviewer** gets each matching entry's `check` as part of its checklist.
  - **Specialists** (`specialist-agents.md`) get the entries for their area. This is where the payoff is largest.
- A size cap per call, so lessons can't crowd out the phase brief. Over the cap, the most specific matches win, and the receipt says which entries were left out.

## Proposing lessons from findings

`buildctl lessons propose` reads every build's state on the machine (`~/.local/state/buildctl/*`), groups findings and rulings by kind and wording across projects, and drafts an entry when the same kind of problem has appeared in two or more projects or three or more phases. Each draft carries its evidence already filled in.

The operator reviews proposals in the console or the terminal UI, the way a debate is decided: accept (it becomes an entry, edited if needed), reject (remembered, so it isn't proposed again), or merge into an existing entry. Accepted entries are committed to the shared repo by the operator.

Proposing reads local state only and makes no model call by default. An optional drafting pass by an agent writes the prose, at a declared cost, and still needs approval.

## Measuring

For each entry, buildctl counts findings of its class before and after the entry was adopted, per project, and shows the trend beside the entry: still recurring, fading, or gone. An entry nothing ever matches, or one reviewers flag as noise, comes up for retirement.

## Out of scope

- Lessons that change buildctl's own safety rules. Those go through buildctl's roadmap, not a lessons entry.
- Public sharing. The repository is private; publishing any part of it is a separate decision.
- Writing to the KB. The keepers can link to entries, but the lessons repository is the source.

## Build order

1. The repository format, and `lessons propose` from local findings, with the console review. Its first run over the existing history fills the repository.
2. `lessons sync` and `status`, and delivery to the implementer and reviewer.
3. Delivery to discovery and specialists.
4. Measurement and retirement.

## Decided

- No hand seeding (JJ, 2026-12-03). The repository starts empty, and the first entries come from `lessons propose` run over the findings history already on this machine (MCPxy, Wyrit, ReplCRM, Meetey, Customer Truth OS and buildctl's own build). That makes `propose` the first thing to prove, so it moves up the build order: the repository format and `propose` with its console review first, then `sync` and delivery.

- A debate ruling the operator decides becomes a lesson automatically (JJ, 2026-12-03). The operator already made the call, so it needs no second approval. When `buildctl debate decide` (or Decide in either UI) records a ruling, buildctl writes a lesson entry with the ruling as its evidence: the project, phase, the finding, both sides' last positions, and the operator's answer and note. Scope comes from the finding: its file path sets `paths`, the project's stack sets `stacks`, and `roles` is the reviewer and the implementer. The entry lands in the project's lessons draft area marked `from: ruling`, and goes to the shared repository the next time the operator commits lessons; nothing is pushed on its own. Debates the agents settle between themselves do not become lessons automatically; they stay findings, and `propose` can still pick them up when they recur.

## Decided in discovery (2026-12-09)

The discovery interview for milestone 0.5.0 recorded these decisions. They replace the original draft where the two differ: most of all, each project keeps its own lessons and build history, a shared repository holds lessons for every project, history from any machine (macOS or Linux) travels with the project, an AI drafts lessons that the operator approves, and operators can write or import their own practices. Decisions marked as Claude's call were technical choices made without the operator.

- **D-1** (Scope). Success counts both ways: a known problem is caught sooner in each build, and repeat problems fall over time. JJ: "both".
- **D-2** (Storage). Two levels of lessons. Each project keeps its own build history and its own lessons in its own repository. A separate shared repository holds the lessons every project can learn from. JJ: "keep the lessons learned from each project within its own repo along with a shared repo for projects to learn from."
- **D-3** (Storage). Build history travels in each project repository, next to the receipts buildctl already pushes, so a Linux build server needs no new access. Follows from D-2.
- **D-4** (Promotion). A project lesson moves up to the shared repository two ways. buildctl suggests it when the same problem shows up in a second project, and the operator approves or declines. The operator can also move any project lesson up by hand at any time. JJ chose both (C).
- **D-5** (Creating lessons). buildctl drafts a project lesson for the operator to approve when the same problem caused a paid fix round in two phases of that project. One-off mistakes do not become lessons. JJ took the recommendation.
- **D-6** (Creating lessons). A debate ruling the operator decides becomes a project lesson automatically, with no second approval, because the operator already made the call. Carried over from JJ, 2026-12-03, and kept in this interview.
- **D-7** (Creating lessons). An AI writes each lesson draft from the findings and the fixes that worked: what went wrong and what to do instead. It is a recorded, budgeted call of about a dollar per draft. The operator approves every draft before it counts. JJ took the recommendation (B).
- **D-8** (Scope). Everything ships in 0.5.0: project history, drafting and approval, rulings as lessons, delivery to the builder and reviewer, sharing between projects, delivery to discovery and specialists, and showing whether each lesson is working so stale ones can be retired. JJ: "I want all in this release".
- **D-9** (Storage). Project lessons live in a lessons folder in the project repository. buildctl governs that folder like the plan: trust init pins it and an agent can never edit it. Project and shared lessons use one file format. Claude made this call; JJ asked for technical calls to be made without him.
- **D-10** (Storage). Build history is kept on its own branch-like reference in the project repository, next to the receipts, and is pushed when receipts are pushed. buildctl writes it after every phase, including phases that stopped. It holds only findings, debate results and stop reasons, with secrets removed, never code, prompts or diffs. A project is known by its git remote address, so the same project built on a Mac and a Linux machine counts once. Claude made this call.
- **D-11** (Sharing). A project names the shared repository and an exact commit of it in build.yaml. The shared repository also keeps the list of projects that share lessons, which the operator edits with a buildctl command. To suggest a lesson for sharing, buildctl reads the other listed projects history, read-only. Claude made this call.
- **D-12** (Creating lessons). The drafting AI runs on the host as a recorded, budgeted call with no write access. It sees only the history entries behind the draft. Claude made this call.
- **D-13** (Delivery). Each agent call gets only the lessons that match its role, its language and the files it touches, under a size cap. The receipt records which lessons each call got and which the cap left out. Claude made this call.
- **D-14** (Storage). While a build is running, nothing writes into a project's lessons folder. Approved lessons, ruling lessons and retirements wait in a pending area in buildctl's control folder. The operator moves them in with one command when the build is idle or at a checkpoint, then commits and pins. Claude made this call after the roadmap review (F-3, F-4).
- **D-15** (Sharing). To read another project's history, buildctl fetches only that project's history reference on the host, with the operator's normal git access, into a local cache. A local clone path also works. Tests use local repositories only. Claude made this call after the roadmap review (F-7).
- **D-16** (Sharing). Shared lessons are copied into lessons/shared/ in the project, pinned by trust init like the project's own lessons. Syncing from a git address runs on the host; tests use local paths only. Claude made this call after the roadmap review (F-8).
- **D-17** (Security). A lesson can never loosen buildctl's rules. Lessons sit below the project's governance in every prompt, can never widen allowed paths, turn on tools or skip checks, and the file format refuses fields that try. The reviewer flags any lesson that tries. Claude made this call after the roadmap review (F-9).
- **D-18** (Security). History entries are written by buildctl itself, like receipts, so they sit outside the rule that only reviewed bytes are committed. No code, prompt or diff text may enter one. Claude made this call after the roadmap review (F-12).
- **D-20** (Delivery). The languages a lesson applies to are worked out from file extensions: a phase's languages from its allowed paths and changed files, a project's from the files it holds. Lessons can also say any. Claude made this call after the second roadmap review (F-14).
- **D-21** (Storage). Moving pending lessons in is allowed when the build is idle or at a checkpoint. A build then refuses to resume until the operator commits and pins again, and says so in plain words. Shared lesson sync and history backfill refuse to run while a build is running. Claude made this call after the second roadmap review (F-9, F-12, F-21).
- **D-22** (Storage). Each machine pushes its history to its own reference, refs/buildctl/history/<machine id>, so two machines never write the same reference and no merge is needed. Claude made this call after the third roadmap review (F-30).
- **D-23** (Security). buildctl only fetches from https, ssh and local path addresses, with other git transports turned off, the address passed after --, into bare caches with hooks off, and reads files with git show at a pinned commit, never a checkout. Addresses are checked when they are written and again before every fetch. Claude made this call after the third roadmap review (F-35, F-37, F-39).
- **D-24** (Security). The drafting command runs inside buildctl's existing agent sandbox with an empty read-only workspace and no access to the project, so it cannot read files even if its tools are on. Claude made this call after the third roadmap review (F-33).
- **D-25** (Delivery). A reviewer cites a lesson by starting a finding's rationale with "Lesson L-n." (or S-n). The review format stays at buildctl-review-v2; buildctl reads the citation from the text. Project lesson ids start with L-, shared ones with S-, and a collision is refused. Claude made this call after the third roadmap review (F-41, F-42).
- **D-26** (Creating lessons). Drafting runs between phases, after a phase finishes and before the next starts, and on demand with a buildctl command. It is skipped with a notice when the daily cap would be exceeded. It reserves its price before the call and settles to the reported cost after, like other agent calls. It uses the same sandbox and sign-in handling as the reviewer role, with an empty workspace in place of the project. Claude made this call after the fourth roadmap review (F-54, F-55, F-57).
- **D-27** (Storage). Before reading history, buildctl fetches every machine's history references for the project from its remote on the host, with the same address checks as other fetches. History listing, drafting and measuring all use that one fetch. Claude made this call after the fourth roadmap review (F-53).
- **D-28** (Creating lessons). A ruling lesson's wording comes only from the operator's answer and note. When the operator left no note, the ruling becomes an ordinary draft for approval instead of a lesson on its own. Claude made this call after the fourth roadmap review (F-68).
- **D-29** (Sharing). Retiring a shared lesson writes a retirement record in the project, outside lessons/shared/, so the shared copy stays on its pin and the other shared lessons keep being delivered. Claude made this call after the fifth roadmap review (F-78).
- **D-31** (Creating lessons). Lesson drafting is set up under the new lessons section of build.yaml, not as a new agent role, because the installed buildctl refuses unknown roles and unknown paid operations. It is off unless set. For now it runs only with the Claude Code CLI, and buildctl itself adds the flag that turns off every tool (--tools "") and refuses a configured command that sets tools another way. With no tools, text in the history cannot make it read files or send anything, even though it signs in and has network like the reviewer. It also runs with an empty workspace. Claude made this call after the tenth roadmap review (F-176).
- **D-32** (Scope). Besides lessons learned from builds, an operator can write practices: their own house rules that no AI could know, such as how commits are written or which tools to use. A practice has no build evidence; instead it records that an operator decided it, with that operator's name and the date, taken from whoever runs the command. Nothing names a particular person. Practices can live in a project or in the shared repository and are delivered, capped and measured like lessons. General engineering advice is out of scope. JJ chose A, and added: "dont hard code it as from JJ, remember this is an open source project and the goal is to make this reusable for anyone using buildctl".
- **D-33** (Scope). An operator can import practices from a document they already have, such as a contributing guide, a style guide or the instruction files they give their AI tools. buildctl has the same locked-down drafting call split the document into separate practices, marks ones that look like general advice the AI already knows, and puts every one in the approval list. Nothing counts until the operator approves it. JJ asked how an operator would bring best practices in, and chose to add this.
