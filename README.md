[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

![buildctl: a supervisor for agent-built software. Codex builds each phase, Claude reviews it, acceptance runs sandboxed, and only reviewed work is committed.](.github/banner.png)
# buildctl

This README covers buildctl 0.5.2.

`buildctl` supervises agent-built software. You write and pin a roadmap that
says what each phase can change and which acceptance commands it must pass.
`buildctl` owns the state, Git history and budget. Agents work in a disposable
clone with no remote.

## Why

AI agents write decent code now. The hard part is leaving one alone. An agent says it's done, and the only proof is tests it wrote itself. It edits files nobody asked about, doesn't stop when it should, and nobody counts what it spends.

`buildctl` locks a written plan, including what "done" means, before any code. It checks the work with tests the builder didn't write, has a second AI review it with read-only tools, runs the agents in a sandbox, stops at a daily spending limit, and waits for your signature where the plan says to. It logs everything, and it learns from the problems that keep costing fix rounds.

## One phase, end to end

1. **Build.** Codex implements the phase in a sandbox with matching pinned lessons.
2. **Test.** Your acceptance commands run in a sandbox with no network. An optional docs writer updates the docs before review.
3. **Review.** A read-only Claude reviewer checks the change and gets checks from matching lessons. A phase can assign files to specialist reviewers, such as a security reviewer.
4. **Decide and commit.** Findings can send work back for fixes, start a debate or stop the build for your decision. `buildctl` commits only reviewed changes on allowed paths. Your roadmap sets checkpoints and merge policy.
5. **Learn.** `buildctl` records findings, debate results and stop reasons in project history. With drafting enabled, the same problem causing paid fix rounds in two phases can lead to a lesson draft for you to review.

[Follow a real build from plan to release notes](https://jej2k5.github.io/buildctl/#end-to-end).

[Watch five animated walks through buildctl](https://jej2k5.github.io/buildctl/how-it-works/).

![The app a real build produced: splitbill's page splitting $84.50 three ways at 18%, $33.24, $33.24 and $33.23.](ui/buildctl_ui/web/docs/media/e2e-product.gif)

## Install

- macOS (`sandbox-exec`) or Linux (bubblewrap 0.8.0 or newer; see [Running on Linux](https://jej2k5.github.io/buildctl/#linux)).
- Python 3.11 or newer.
- The `codex` CLI (implementer) and the `claude` CLI (reviewer). On macOS, log both in: `codex login`, `claude auth login`. On Linux, give them API keys.

`buildctl` installs straight from GitHub with [uv](https://docs.astral.sh/uv/), which also fetches Python 3.11 or newer if the machine lacks it.

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh   # install uv
uv tool update-shell                               # put uv's tools on PATH, then open a new terminal

R=git+https://github.com/jej2k5/buildctl.git
uv tool install "$R"                                                       # the supervisor
uv tool install "buildctl-ui[tui] @ $R#subdirectory=ui" --with "buildctl @ $R"  # optional: the console and terminal UI
uv tool install "buildctl-discover @ $R#subdirectory=discover" --with "buildctl @ $R"  # optional: discovery that drafts the roadmap
uv tool install "buildctl-drafts @ $R#subdirectory=drafts" --with "buildctl @ $R"      # optional: release drafts and recorded demos
```

The optional packages need `--with "buildctl @ $R"` because buildctl is not on PyPI. `uv tool upgrade --all` picks up the latest version later.

Working on buildctl itself? Clone it and install the packages editable instead:

```sh
git clone https://github.com/jej2k5/buildctl.git && cd buildctl
pip install -e .            # the supervisor
pip install -e './ui[tui]'  # optional: the console and terminal UI
pip install -e ./discover   # optional: discovery that drafts the roadmap
pip install -e ./drafts     # optional: release drafts and recorded demos
```

## Quick start

Write `build.yaml` and the phase prompts in the repository you want built.
See [Writing a roadmap](https://jej2k5.github.io/buildctl/#roadmap) for a minimal example.
Run these commands from that repository.

```sh
git add build.yaml prompts/ && git commit -m "Roadmap"
buildctl trust init --to "$(git rev-parse HEAD)" --confirm "$(git rev-parse HEAD)"
buildctl isolation verify
buildctl auth check
buildctl bootstrap
buildctl start
```

Recording is on by default. In `build.yaml`, give the Codex role `--json`
and the Claude role `--output-format stream-json --verbose`. Validation
refuses role commands without the required flags while recording is on.
To turn recording off, set `evidence.recording` to `off`. Commit the
change and pin the new commit. [What agents did](https://jej2k5.github.io/buildctl/#evidence).

## Manual map

The [manual](https://jej2k5.github.io/buildctl/) is also in `docs/` and in
the web console at `/docs/`.

- [Start](https://jej2k5.github.io/buildctl/#start) covers setup. [How it works](https://jej2k5.github.io/buildctl/#how-it-works) follows a phase through review and covers the [docs writer](https://jej2k5.github.io/buildctl/#documentation).
- [Trust and the sandbox](https://jej2k5.github.io/buildctl/#trust) explains what a pin locks. [Guarantees and limits](https://jej2k5.github.io/buildctl/#limits) describes what the checks can establish.
- [Running and watching](https://jej2k5.github.io/buildctl/#running) covers
  [debates](https://jej2k5.github.io/buildctl/#debates) and spending. In
  `buildctl costs`, Flat shows reservations and Reported shows the dollars
  agents supplied. Set `limits.max_phase_cost_usd` to cap reservations per
  phase across attempts. The [host release check](https://jej2k5.github.io/buildctl/#release-check)
  runs a candidate against sample projects with stand-in agents.
- [Lessons](https://jej2k5.github.io/buildctl/#lessons) explains how to approve
  a draft, apply pending lessons, then commit and pin them. A debate ruling
  with your note queues a lesson for apply. Matching lessons reach builders,
  reviewers, discovery and specialists. Write a practice for a house rule or
  import a guide into practice drafts. Share lessons across projects through
  a pinned shared repository. [See project history](https://jej2k5.github.io/buildctl/#project-history)
  and compare finding counts before and after lesson delivery.
- [When it stops](https://jej2k5.github.io/buildctl/#stops) gives the next action for each stop code from `buildctl status`.
- [Reference](https://jej2k5.github.io/buildctl/#reference) lists commands and settings. Use [skills](https://jej2k5.github.io/buildctl/#skills) to give roles pinned instructions. Declare [generated files](https://jej2k5.github.io/buildctl/#generated-files) to check that an offline rebuild produces the same bytes.

### The console

`buildctl-ui` opens a local web console over your build. Use `buildctl-ui tui` for the terminal. Both show the plan, progress, stops, phase details, history, setup and lessons. They offer actions the build can accept and ask for typed confirmation when you pin or approve. Use `buildctl-ui --demo` to explore a synthetic build without spending anything. Pick `blocked` (the default), `checkpoint`, `ceiling`, `unknown`, `running`, `debate`, `ruling`, `docs`, `drafts` or `fresh`.

The web console and terminal Progress tab show elapsed phase and step times, progress counts, and a heartbeat indicator. In the terminal, press 4 for Phases to read agent activity, open findings, call timings, files, and the docs writer's report. Press Enter on an activity row or file to open it. See [The console](https://jej2k5.github.io/buildctl/#console).

![A stop in the console: the plan names what waits on you, the Stop view says what happened and what to do, the findings, and only the actions buildctl accepts.](ui/buildctl_ui/web/docs/media/stop.gif)

These recordings come from the console's demo builds, made with `buildctl-drafts`' own recorder (see below).

### Release drafts

`buildctl-drafts` writes release material for a finished milestone: release notes, positioning, a launch post, a demo script and a social post in your own voice. Every factual claim must cite a source that exists in the milestone (a commit, an exact quote from a file or the changelog, or an open finding), and plain code checks each one. Nothing is ever posted: you read each draft beside its list of claims, then sign or discard it in the terminal or in the console's Drafts view. Writer calls count against the build's daily cap.

```sh
buildctl-drafts make --milestone mvp
buildctl-drafts list
buildctl-drafts approve release-notes      # or discard
buildctl-drafts record --milestone mvp     # record the committed demo scenario; free
```

`record` starts the product from the milestone's commit on fictional data, sandboxed with loopback only so it reaches nothing, and drives a headless Chrome through a scenario you commit, capturing a frame per step and a GIF. Recording works on macOS for now. See [Release drafts](https://jej2k5.github.io/buildctl/#drafts) and [Recorded demos](https://jej2k5.github.io/buildctl/#demos).

![Release drafts in the console: a draft whose claims all cite a source, a draft with an unbacked claim shown first, and the signature that approving needs.](ui/buildctl_ui/web/docs/media/drafts.gif)


### Discovery

`buildctl-discover` drafts the roadmap for you. Anyone with the requirements talks to an agent they already use (Claude Code, Codex, Gemini CLI, Claude Desktop); the agent records each decision, proposes phases with acceptance contracts, and asks for a roadmap review, all through MCP tools. The proposal files are rendered from that record, never written by hand. You, the operator, finalize it into the working tree, then commit and pin it as usual. Discovery never commits and never pins.

```sh
buildctl-discover start                    # in the repository; you are the operator
buildctl-discover check                    # the check: buildctl validate plus discovery's rules
buildctl-discover status                   # shows the proposal digest
buildctl-discover finalize --confirm <first 8+ characters of the digest>
```

Use `buildctl-discover start --amend` to propose changes to a pinned roadmap.
Review the finalized diff before you commit and pin it.
[Amending a pinned roadmap](https://jej2k5.github.io/buildctl/#discovery-amendment).

Point the agent at the server. For Claude Code, in `.mcp.json` or with `--mcp-config`:

```json
{"mcpServers": {"discover": {"command": "buildctl-discover",
  "args": ["--repo", "/path/to/repo", "--as", "Sam", "serve"]}}}
```

`serve` runs as the requirements owner; `serve --role operator` also allows accepting risks. The agent should load the server's `discovery_interview` prompt first. The design and its reasoning are in [`docs/planning/discovery-scope.md`](docs/planning/discovery-scope.md).

## Development

Use an interpreter with Textual installed. The runner sets the import paths
for all four test suites.

```sh
python scripts/run_tests.py
```

Run `python docs/build.py` after editing the manual. `tests/fixtures/target/`
holds the Relay configuration used to test validation and run console demos.

## License

buildctl is open source under the [Apache License 2.0](LICENSE). Copyright 2026 John Joseph; see [NOTICE](NOTICE). The `ui/`, `discover/` and `drafts/` packages carry their own copies of both files so each ships its license.
