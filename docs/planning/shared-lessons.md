# Spec: a shared lessons repository that shapes future builds

Status: drafted 2026-12-03, filed 2026-12-04. Not built and not in milestone 0.4.0; a candidate for the milestone after it. Specialists (0.4.0) are its largest consumer, so it follows them.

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

A separate private Git repository, for example `jej2k5/buildctl-lessons`. One Markdown file per entry:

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
