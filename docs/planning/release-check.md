# Spec: try the installed buildctl before signing off a release

Status: drafted 2026-12-05 against `57d357b`. Updated the same day: Node added, and set up as phases 29 to 31 of milestone 0.4.1. Not built.

## The problem

Two bugs shipped in 0.4.0, and the implementer and reviewer had no way to catch either one.

- **Dollars printed with every digit.** `buildctl costs` showed `$3.1711002`. The phase 23 prompt never said how to show dollars. Codex chose to keep every digit and wrote a test that locks it in. The reviewer checked the work against the prompt, so it passed. The "plain words on screen" rule should have caught it, but the reviewer reads code and tests, never the output a person sees.
- **A Python the sandbox can't run.** When buildctl itself was installed on uv's managed Python inside the home folder, every `{python}` check failed with "Operation not permitted". buildctl treated those failures as broken code and paid for rounds of fixes that could never pass ($8 in the third splitbill run). The code dates from the first import on 2026-10-06, so no 0.4.0 phase changed it. buildctl's own gate runs on a fixed Python at `/Users/Shared/buildctl-gate`, so a self-build never reaches that code path. The same problem hit Node on 2026-11-19 (`bc2a640`), and the fix covered only Node.

Reviewing a phase's changes catches bugs in those changes. It misses code no phase touched, and anything that only shows up when a person runs the installed tool on a real machine. The splitbill demo rerun found both bugs because it was the first time anyone used 0.4.0 the way an operator does.

## Why this can't be a phase step

A phase runs sealed in the sandbox. It can't read buildctl's control folder, the installed tools, or the home folder. The 0.4.0 release phase got blocked when its prompt asked it to run `buildctl costs`: 16 calls and three debates before it stopped (fixed by hand in `d65e079`). So this check runs on the host, before the final sign-off. It can't be something an agent is asked to do.

## What to build

### Part 1: no paid fix rounds for machine problems (phase 29)

Made by hand before the build: buildctl refuses at start when its own Python is hidden from the sandbox and a check uses `{python}` (`4dde945`), and a check the sandbox couldn't start stops at `GATE_ENVIRONMENT_FAILURE` (PR #37). Node was missed: `node_executables()` refuses a hidden or missing Node only during the gate, as a provisioning failure, which goes to a paid fix round. JJ found the gap on 2026-12-05 by asking whether the release check covered Node. Phase 29 gives Node the same up-front refusal, makes every machine-caused provisioning failure stop the phase, and looks for others like it.

### Part 2: the release check script (phase 30)

As below, with one change: the script runs two projects, not one. A **Python** project (`{python} -m unittest`) and a **Node** project with an empty lockfile (`{node} --test`), so neither needs the network. `--with-typescript` adds a third that installs `typescript` and runs `{npx} tsc --noEmit`, which does download.

### Part 3: the sign-off shows it (phase 31)

As in section 2 below. The script writes `release-check.json` to the project's control folder; a read-only `buildctl release-check` command reads it; both UIs show its answer at sign-off by running that command.


### 1. `scripts/release_check.py`, run on the host

Before the `mvp_completion` sign-off, the operator runs:

```sh
python scripts/release_check.py --from <path or git ref of the release candidate>
```

It doesn't touch the operator's install or their projects. It:

1. Installs the candidate into a throwaway uv tool folder outside the home folder, on the same Python the operator's own install uses. If that Python is inside the home folder, it stops and says so. That's the 0.4.0 bug, caught before release.
2. Creates a tiny project in a temp folder: one Python module, one test, one phase whose check is `{python} -m unittest`.
3. Gives that project stand-in agents: two small scripts outside the home folder. The implementer writes a fixed change. The reviewer approves it in the format the real reviewer uses. No paid calls, so the check is free and runs the same way every time.
4. Pins the project, runs `buildctl isolation verify`, then `buildctl run`. The phase has to finish: the product environment gets built, the test passes inside the gate sandbox, and the commit is made with its receipt.
5. Runs every command an operator reads after a run and saves what each one prints: `status`, `costs`, `evidence verify`, `inspect`.
6. Checks that saved output against the plain-words rules it can test mechanically:
   - dollar amounts have exactly two decimals
   - no Python tracebacks
   - no em dashes
   - no raw stop codes without plain words next to them
7. Prints one line per step, pass or fail, and saves the output to a folder the operator can read.

Steps 4 to 6 would have caught both 0.4.0 bugs.

### 2. The sign-off asks for it

At the `mvp_completion` checkpoint, the console and the terminal UI show whether a release check has passed for the commit being signed off. If none has, they show "No release check for this commit" next to the approve button. A failed check shows which step failed. Either way the approve button still works: the check warns and never blocks, because the operator decides.

### 3. The release phase prompt says where the check lives

The release phase writes no check results. Its prompt says the operator runs the check on the host and pastes the result into the release notes, the same way the cost figures were handled in `d65e079`. Done in the 0.4.1 setup: `prompts/phases/phase-32-release.md`.

### 4. Fix a whole class of problem, not one instance

Done in the 0.4.1 setup. Added one line to the reviewer prompt: when a phase fixes a problem in one place (one tool, one platform, one file type), check whether the same problem exists in the siblings, and name any it leaves open. The Node fix in `bc2a640` would have raised Python.

## Not in scope

- Running real paid agents in the check. The splitbill end-to-end run stays the paid proof and is filmed for the manual. This check is the free one, run before every release.
- Linux. The first version runs on macOS. The same script should run under bubblewrap later. The Linux CI job is the place to try it.

## Decided

- A failed or missing release check warns at sign-off and never blocks it. JJ, 2026-12-05.
