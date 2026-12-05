# Roadmap

buildctl builds itself. The supervisor runs from a pinned install of v0.3.0; this repository is only the thing being built, so a phase never edits the running supervisor. Work up to `bd57747` was built by hand. Milestone 0.3.0 (phases 0 to 10) shipped on 2026-12-04 as v0.3.0.

## Milestone 0.4.0: specialist sub-agents, chosen by discovery

First, four fixes for problems the 0.3.0 build exposed (phases 11 to 14). Then specialists: the reviewer splits a phase's review across specialists picked for it and combines their findings into one verdict, the implementer gets short briefs from them, and discovery decides which specialists a project needs and which phases use them (phases 15 to 22, 26 and 27), with real cost tracking before the UIs and the benchmark (phases 23 to 25). Spec: `docs/planning/specialist-agents.md`.

11. Guard every terminal UI lookup against startup and shutdown
   No terminal UI lookup can crash the app while it starts or closes, so a UI test can't fail at random and stop a phase.
12. The secret scan reads only what a phase added
   buildctl's secret check looks only at what a phase added, not at fake secrets already in the file.
13. The UIs run the installed buildctl, not the folder's
   The web console and terminal UI always run the installed buildctl, whatever folder they were started from.
14. A writable temp folder for every sandboxed role
   Every sandboxed agent gets its own writable temp folder outside the workspace.
15. Specialists in build.yaml, pinned
   A project can list specialists and which phases use them, pinned by trust init.
16. Route the review to specialists, with a coverage check
   Each changed file goes to the specialists who cover it, and every file is read by someone.
17. Specialist reviews in parallel, each budgeted
   Specialists review in parallel, each one a recorded, budgeted call.
18. One combining review gives the verdict
   A final review looks at what falls between areas and gives the single verdict.
19. Specialist briefs for the implementer
   Before building, the implementer gets a short brief from each specialist.
20. Discovery proposes specialists and per-phase picks
   Discovery proposes the specialists a project needs and picks them per phase, with reasons.
21. The roadmap review checks the picks
   The roadmap check refuses picks without reasons, unused specialists and briefs that loosen rules.
22. Discovery adds specialists to a pinned roadmap
   Discovery can add specialists to an existing project's plan without touching finished phases.
23. Record what each agent call reports it cost
   Every call's reported cost and tokens are kept in a usage log and the receipt, and `buildctl costs` shows them.
24. Charge the reported cost and add a limit per phase
   The daily cap counts reported cost when it's higher than the estimate, and an optional limit stops a costly phase to ask.
25. Keep specialist reviews cheap
   Specialist prompts share one prefix, a failed review reruns only the specialists it needs, and caching becomes a setting.
26. Specialists in both UIs
   Both UIs show which specialist found what, who read each file, and what each call cost.
27. A seeded-bug benchmark for specialists
   A benchmark with planted bugs measures whether specialists catch more, and what each bug caught really cost.
28. Release 0.4.0
   Version 0.4.0, the changelog, and a manual that matches.

## Milestone 0.3.0 (shipped)

Phases 0 to 10: changelog, generated files, terminal phase detail, live progress, release. See `CHANGELOG.md`.

## Later

- Shared lessons across projects: `docs/planning/shared-lessons.md`.
- Demos, posts and release notes made by buildctl: `docs/planning/self-hosted-launch.md`, `docs/planning/narrator-carryover.md`.
- Chunked review for very large changes: `docs/planning/large-changes.md`.
