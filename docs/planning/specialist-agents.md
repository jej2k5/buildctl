# Spec: specialist sub-agents for the implementer and reviewer

Status: captured 2026-12-03 against `07c42c8`. Scheduled for milestone 0.4.0 (phases 15 to 24). The 2026-12-04 decision below replaces the hand-written roster in "Declaring specialists"; where the two disagree, the decision wins.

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

## Decided 2026-12-04: discovery picks the specialists

JJ: sub-agents are milestone 0.4.0, and the discovery process determines which specialist roles each phase needs.

Discovery already reads the repo and drafts the phases, so it knows what each phase will touch before any code exists. It proposes the specialists too. This replaces the hand-written `specialists:` block above and its "pick specialists from the paths a phase changes" default.

### The flow

1. **Discovery proposes the roster.** While drafting a roadmap, `buildctl-discover` reads the repo's stack (languages, frameworks, migrations, UI, CI, trust boundaries) and proposes the specialists this project needs. Each gets a brief file (`prompts/specialists/<name>.md`), the paths it covers, the skills it loads, and a one-line reason tied to something real in the repo ("`migrations/` has 40 Alembic revisions").
2. **Discovery picks per phase.** Each phase in the draft names the specialists it uses, each with a reason, plus an estimate of the extra cost. A phase with no specialty work picks none and runs exactly as today.
3. **The operator approves, as now.** The roster, the briefs and the picks appear in the roadmap diff with the rest of the draft. The roadmap review checks them (below).
4. **Pinned, like everything else.** Approval commits the roster to `build.yaml` and the briefs to `prompts/specialists/`, and `trust init` pins them. Discovery only proposes. Nothing an agent writes at run time can add a specialist or change a pick.

### The config shape

All phases of 0.4.0 build against this shape. Any change to it is a spec change, not a phase's call.

```json
{
  "limits": {"max_specialists_per_phase": 6},
  "operation_cost_usd": {"review_specialist": 2, "review_combine": 2, "implement_brief": 1},
  "specialists": {
    "frontend": {
      "paths": ["ui/**"],
      "brief": "prompts/specialists/frontend.md",
      "skills": ["impeccable"],
      "reviewer_only": false,
      "reason": "ui/ holds the web console and terminal UI"
    }
  },
  "phases": [
    {"number": 3, "name": "...", "specialists": [{"name": "frontend", "reason": "adds a console panel"}]}
  ]
}
```

- `specialists` is optional. Absent or `{}`, and no phase names any, means today's behaviour, byte for byte.
- A phase's `specialists` names only roster entries, at most `max_specialists_per_phase`, each with a non-empty reason.
- `paths` uses the same glob rules as `allowed_paths`. `brief` must be a file under `prompts/specialists/`, pinned like phase prompts. `skills` uses the existing skills mechanism.
- `reviewer_only: true` means the specialist reviews but writes no implementer brief.

### Run time

- **Reviewer:** each changed file goes to every picked specialist whose `paths` match it. A file none of them covers goes to the generalist reviewer, so every file is read and the receipt says by whom. Specialists review in parallel, read-only, each with the phase brief, its own brief, its skills, its files, and an outline of the whole change. One combining review then looks only at what falls between areas, merges duplicate findings by `claim_key`, and gives the single verdict.
- **Implementer, v1:** one writer. Before it starts, each picked specialist that isn't `reviewer_only` writes a short read-only brief for its area, and the implementer gets those with the phase prompt.
- **Budget:** every specialist call is a recorded buildctl call, reserved against the daily cap before it runs. The CLIs' own helper features stay off.

### The roadmap review checks

A roadmap draft fails the check while any of these hold:
- A pick names a specialist that isn't in the roster, or has no reason.
- A phase picks more than `max_specialists_per_phase`.
- A roster entry no phase picks.
- A brief that tries to loosen a rule: widen allowed paths, turn on a tool, skip review or tests.

And it raises a finding (the operator decides) when a phase whose allowed paths touch authentication, the sandbox, secrets, networking or governance code picks no security specialist.

## Open questions, settled 2026-12-04

- **Which specialists ship as examples?** None as fixed config. Discovery carries templates for frontend, data, security and tests and adapts them to the repo. A project can add others.
- **Does security run on every phase?** No. Discovery picks it per phase like any specialist, and the roadmap review raises a finding when a phase touching trust boundaries leaves it out.
- **Build order against `large-changes.md`?** Specialists come first. The combining review is built in 0.4.0 (phase 18) so that chunked review can feed the same step later.
- **Discovery on an existing project.** Discovery v1 only drafts new roadmaps. Adding a roster and picks to a pinned roadmap needs the narrow part of amendment mode (`discovery-scope.md`): append to, or change, phases that haven't run, never completed ones. That's phase 22.

## Decided 2026-12-04, later: real cost comes before the benchmark

Status: decided by JJ at the checkpoint before phase 20. Adds phases 23 to 25 and moves the UIs, the benchmark and the release to 26, 27 and 28. Where this section and an earlier one differ, this one wins.

### What the 0.3.0 and 0.4.0 builds showed

buildctl budgets every agent call at a flat rate from `operation_cost_usd` ($2 for an implementation or review). What the agents report is different:

- The Claude CLI reported $90.41 for the 18 reviews of phases 0 to 17, about $5 each, from $1.08 to $11.65. The flat budget counted $36 for the same calls.
- A review's cost follows the size of what it is sent. Each review sends its whole package in one or two turns: 290,000 to 1.4 million input tokens. Almost all of it is written to the CLI's one-hour prompt cache and almost none is read back (about 8,000 cache-read tokens a call). A cache write costs more than plain input, so a one-shot review pays extra for a cache nothing uses.
- Codex reports tokens, not dollars: 63 million input tokens over the same phases, 61.5 million of them cached, and 320,000 output tokens. What that costs depends on the operator's plan, so buildctl can't price it on its own.
- buildctl already parses these figures from each agent's output (`reported_usage` in the activity feed), but they reach neither the cost log, the receipt nor the daily cap. Records can be pruned, so today the figures can be lost.

For specialists this matters more than for one generalist. Cost follows the bytes sent, so splitting a review by routed files doesn't multiply the file part, but every specialist pays again for the shared part (phase brief, outline, its own brief), and a failed review today reruns every call.

### Rules

1. **Record what agents report.** After every agent call, the reported usage (cost when the CLI gives one, tokens always) is written to a separate usage log next to the cost log and, when the phase completes, into the phase receipt. It is labelled as the agent's word, like other reported rows.
2. **The flat rate stays the reservation.** A call reserves its configured cost before it starts, as now; a call that can't be reserved doesn't start.
3. **A report can raise the charge, never lower it.** After the call, if the agent reported more than was reserved, the difference is charged against the daily cap. If it reported less, the reservation stands. A reported figure comes from the agent's own output and can't be used to free up budget.
4. **The cost log's format doesn't change.** Its reader refuses any line without exactly its five fields. A top-up is an ordinary line in that shape (provider `reported_topup`, its own operation id). Usage details live in the separate usage log.
5. **An optional limit per phase.** `limits.max_phase_cost_usd`, when set, caps what one phase may be charged across all its attempts. When the next call would pass it, the phase stops and asks, with a new stop code, and the operator can grant more the way an extra attempt is granted today. Not set means no per-phase limit, as today.
6. **Specialists stay cheap.** The shared part of every specialist prompt comes first and is byte-identical across the phase's calls. Caching for one-shot reviews is a setting the benchmark tests, not a default buildctl assumes. When a review fails, only the specialists whose routed files changed since their last review, or who raised a blocking finding, run again. The rest are carried over and the receipt says so. The coverage check and the combining review always run again.
7. **The benchmark scores reported cost.** Cost per bug caught uses the usage log, not the flat ledger, and shows Codex as tokens.
