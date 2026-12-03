# Spec: specialist sub-agents for the implementer and reviewer

Status: captured 2026-12-03 against `07c42c8`. Not built.

## The goal

JJ: use sub-agents in the implementer and reviewer, each covering a specific area of the stack.

Today each phase has one implementer call (Codex) and one reviewer call (Claude). A phase that touches a database migration, an API route, a React page and a CI file gets one generalist writing all four and one generalist reviewing all four. Specialists would bring a narrower brief and the right skills to each area: a frontend reviewer that loads `impeccable`, a data reviewer that knows migrations have to run both ways, a security reviewer that only hunts for trust-boundary mistakes.

## The design choice: buildctl runs the specialists, not the agent

Both CLIs can spawn helpers of their own (Claude Code's agent tool, for one). That route is rejected for anything that counts:

- **buildctl can't see inside it.** A helper spawned inside the agent's process shows up only as the agent's own account of it ("agent says"), never as something buildctl observed. The core promise, that buildctl knows who did what, would get weaker exactly where the work splits.
- **The reviewer's limits wouldn't hold.** The reviewer runs with a pinned tool list (`--tools Read,Grep,Glob`). Turning on the agent tool to let it spawn helpers widens that list, and agent evidence already flags `reviewer_tool_outside_allowlist`.
- **Cost would be invisible.** The daily cap reserves money per buildctl call. Helpers inside a call spend inside a reservation sized for one agent.

So each specialist is an ordinary buildctl agent call: its own prompt, skills, scope, record, receipt and cost line. The agent CLIs' own helper features stay off.

## Declaring specialists

Specialists live in `build.yaml`, so `trust init` pins them and no agent can add or change one:

```yaml
specialists:
  frontend:
    paths: ["ui/**", "*.css", "*.tsx"]
    brief: prompts/specialists/frontend.md
    skills: [impeccable]
  data:
    paths: ["migrations/**", "src/*/storage/**"]
    brief: prompts/specialists/data.md
  security:
    paths: ["**"]            # sees everything, hunts one class of problem
    brief: prompts/specialists/security.md
    reviewer_only: true
```

A specialist is a brief (what to care about, what to ignore), the skills it loads (the existing skills mechanism, unchanged) and the paths it covers. A phase can name which specialists it uses; by default, buildctl picks them from the paths the phase changes.

## The reviewer: parallel specialists, one verdict

This is the half to build first. Reviews are read-only, so specialists can run side by side without stepping on each other.

1. **Route the change.** Each changed file goes to every specialist whose `paths` match it. A file no specialist covers goes to a generalist reviewer. Every changed file is read by at least one reviewer, and the receipt records which.
2. **Specialists review in parallel.** Each gets the phase brief, its own brief, its skills, and the files routed to it, plus an outline of the whole change (every changed file and symbol), so it knows what moved outside its area.
3. **One combining review decides.** A final reviewer gets every specialist's findings and the outline, and looks only at what falls between areas: an API contract changed by one specialist's files and consumed by another's, a migration and the code that assumes it, a check done in one layer and relied on in another. It merges duplicate findings by `claim_key` and gives the single pass or fail.

This is the same shape as chunked review in `large-changes.md` (split, review with a map, combine). They should share one implementation: chunked review splits by size, specialist review splits by area, and both feed the same combining step.

Findings carry the specialist that raised them. A debate over a finding pits the builder against that specialist's finding, as today.

## The implementer: one writer, specialists on call

Writers are harder. Two agents editing one workspace at once collide, and splitting a phase's files between writers recreates the between-areas problem on the write side.

**Version 1: one writer, with specialist advice.** The implementer stays a single call. Before it starts, each specialist that covers the phase's paths writes a short brief for that area from the phase prompt (read-only, no code): what to watch for, what the repo already does, which tests to add. The implementer gets those briefs with the phase prompt. Every brief is a recorded call with its own receipt.

**Version 2, only if version 1 isn't enough: specialists write in turn.** A phase declares parts, each owned by one specialist with disjoint allowed paths. The parts run one after another in the same workspace, so each sees the last one's work, and buildctl refuses any write outside a part's paths. The gate and the review run once, over the whole phase. Parallel writers stay out of scope.

## Rules

- **Specialists are pinned.** Briefs, paths and skills sit in `build.yaml` and `prompts/specialists/`, so changing one means committing and `trust init`.
- **Coverage is checked, not hoped for.** If routing leaves a changed file unread, the review doesn't run, it stops.
- **Every specialist call is budgeted.** New `operation_cost_usd` entries (`review_specialist`, `implement_brief`), reserved before the calls run. A cap on specialists per phase (say 6).
- **Each specialist uses the role's CLI and login** (Claude for review, Codex for implementation, or whatever the role is set to), so no new setup.
- **No specialists means today's behaviour.** A build that declares none runs exactly as it does now.

## Proof

- Kernel tests: routing covers every changed file; an uncovered file stops; specialist findings merge by `claim_key`; the combining reviewer's verdict is the phase's verdict; costs are reserved per call.
- A seeded-bug benchmark before claiming it helps: a phase with known bugs planted across layers (one inside an area, one between areas), reviewed by the generalist and by specialists plus the combining review. Specialists earn their cost only if they catch more, at what price.

## Where it goes

`buildctl/supervisor/` (routing, the parallel review step, the shared combining step with `large-changes.md`), the config schema, agent evidence (a specialist field on each record), both UIs (findings and activity labelled by specialist), `docs/08-reference.md`.

## Open questions

- Which specialists ship as examples? Frontend, data, security and tests cover most repos buildctl runs today.
- Does the security specialist run on every phase, or only phases touching declared trust boundaries?
- Build order against `large-changes.md`: the combining step is shared, so whichever comes first builds it.
