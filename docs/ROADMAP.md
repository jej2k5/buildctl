# Roadmap

buildctl builds itself. The supervisor runs from a pinned install of the latest release (v0.5.0 for the next milestone); this repository is only the thing being built, so a phase never edits the running supervisor. Work up to `bd57747` was built by hand. Milestone 0.3.0 (phases 0 to 10) shipped on 2026-12-04 as v0.3.0. Milestone 0.5.0 (phases 35 to 52) shipped on 2026-12-11 as v0.5.0. Milestone 0.5.1 (phases 53 and 54) shipped on 2026-12-12 as v0.5.1.

## Milestone 0.5.2: how it works diagrams on the site

A page of five animated walks through buildctl: one build start to finish, who can touch what, one phase step by step, using it with an existing project, and a code map for contributors. Each walk has captions, an optional narrator and a receipt that prints one line per step. It was drawn by hand outside buildctl and reviewed by JJ on 2026-12-12 and 12-13. The generator, `docs/diagrams/diagrams.py`, and the narration clips, recorded on the host with Kokoro-82M, come in by hand as inputs. Phases can't record audio, because they run with the network off and without the voice model. This milestone puts the page on the manual's site through buildctl, so a reviewer checks its claims against the code. The clips are served as files rather than packed into the page. A test fails when a caption has no matching recorded clip. The site's publishing workflow copies the clips next to the page; the console's offline copy uses the browser's voice instead.

55. How it works diagrams on the site
   The page is published at `how-it-works/`, linked from the README and the How it works chapter, under 600KB with narration loaded as separate files, and a test keeps captions and recorded clips in step.
56. Release 0.5.2
   Version 0.5.2 is released with a changelog and manual that match.

## Milestone 0.5.1: docs that match the product (shipped)

Shipped 2026-12-12 as v0.5.1 (PR #48). One hand commit, `73c167f`, followed the final sign-off; the release notes name it.

The 0.5.0 README never mentioned lessons, and the Lessons chapter grew one section per phase, in reverse order of use. No step in the build read the docs as a whole: each phase documented its own change, the release phase bumped the version line, and the reviewer only sees changes. Found by JJ on 2026-12-11 after the 0.5.0 release. This milestone rewrites the docs through buildctl, so a reviewer checks them against the code, and adds a test that fails when the README stops linking a manual chapter. It is also the first build to receive a practice: release phases must check that the docs cover every user-facing feature.

53. Docs that match 0.5.0
   The README and manual describe every feature through 0.5.0, the Lessons chapter reads in the order you use it, and a test keeps the README linked to every chapter.
54. Release 0.5.1
   Version 0.5.1 is released with a changelog and manual that match.

## Milestone 0.5.0: lessons and practices (shipped)

Shipped 2026-12-11 as v0.5.0 (PR #46). One hand commit, `c929331`, followed the final sign-off; the release notes name it.

Each project learns from its own builds, and projects learn from each other through a shared lessons repository. buildctl keeps each build's findings with the project's receipts, so builds on any machine count. An AI drafts a lesson when the same problem costs fix rounds twice, the operator approves it, and a debate ruling becomes a lesson on its own. Operators can also write or import their own practices. Lessons reach the builder, the reviewer, discovery and the specialists, pinned and capped, and each one shows whether it is working. A security reviewer checks every phase that touches trust, prompts or fetching. Planned in discovery on 2026-12-09; decisions in `docs/planning/shared-lessons.md`.

35. Lesson files and where they live
   Lessons have one checked file format, and you can list and read a project's lessons.
36. Keep each project's build history with its receipts
   Every build, on a Mac or a Linux machine, leaves its findings and stops in the project's own repository.
37. See and backfill build history
   You can see each project's recorded history and fill in history for builds that ran before this release.
38. Find problems that keep costing fix rounds
   buildctl spots problems that have cost you fix rounds twice.
39. Draft project lessons from repeated fix rounds
   When a problem costs you fix rounds twice, a written lesson is waiting for your approval.
40. Approve lessons from the terminal
   You approve, edit or decline lesson drafts from the terminal, and move approved ones in when the build is idle.
41. Resume safely after lessons change
   A build never runs on lessons you haven't pinned, and picks up where it stopped once you do.
42. Import practices from an existing document
   You can turn a style guide or instruction file you already have into practices, approving each one.
43. Lessons view in both screens
   You approve, edit or decline lesson drafts from the web console or the terminal screen.
44. Debate rulings become lessons
   A debate you settle with a note becomes a lesson without a second approval.
45. Give project lessons to the builder and reviewer
   The builder follows your project's lessons, and the reviewer checks for them, on every phase.
46. Pin the shared lessons repository
   Projects can use lessons from the shared repository, pinned to an exact version.
47. List the projects that share lessons
   You keep the list of projects that share lessons.
48. Move lessons up to the shared repository
   Lessons that matter everywhere move to the shared repository, by your hand or at buildctl's suggestion.
49. Give lessons to discovery and specialists
   Discovery plans around known traps, and each specialist gets the lessons for its area.
50. Show whether each lesson is working
   Each lesson shows whether its problem is fading, and stale ones are flagged for you to retire.
51. Suggestions and lesson trends in both screens
   You see in either screen which lessons are working, approve suggestions to share, and retire stale ones.
52. Release 0.5.0
   Version 0.5.0 is released with a changelog and manual that match.

## Milestone 0.4.2 (shipped)

Real cost next to the flat charge on screen, plus two fixes found in the Yapkie build. Cost totals asked for by JJ on 2026-12-05 while watching the Yapkie build in the terminal UI.

33. Real cost totals in both UIs
   Both UIs show the agent-reported cost beside the flat charge, per phase and for the whole build, from a new `buildctl costs --json`.
34. Keep file modes and stop repeat failures
   A script the builder makes executable stays executable when committed, and buildctl stops paying for fix rounds that don't change the failure. Found in the Yapkie build on 2026-12-06.

## Milestone 0.4.1 (shipped)

Fixes from the 0.4.0 demo rerun, and a check that runs the installed buildctl before sign-off. Three fixes were made by hand on `main` first (PRs #36 and #37): refuse a Python the sandbox can't run, dollars to the cent, and stop when the sandbox can't start a check. Spec: `docs/planning/release-check.md`.

29. Refuse tools the sandbox can't run, before any paid call
   Node gets the same up-front refusal as Python, and machine problems found while setting up a check stop the phase instead of paying for fix rounds.
30. A free release check, run on the host
   A script installs the candidate and runs a Python project and a Node project end to end with stand-in agents, then checks what buildctl prints.
31. Show the release check at sign-off
   Both UIs show whether a release check passed for the commit being signed off. It warns and never blocks.
32. Release 0.4.1
   Version 0.4.1, the changelog, and a manual that matches.

## Milestone 0.4.0: specialist sub-agents, chosen by discovery (shipped)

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

- Demos, posts and release notes made by buildctl: `docs/planning/self-hosted-launch.md`, `docs/planning/narrator-carryover.md`.
- Chunked review for very large changes: `docs/planning/large-changes.md`.
