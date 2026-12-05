# Phase 30: A free release check, run on the host

Spec: `docs/planning/release-check.md`, section "Part 2: the release check script". It overrides anything here that differs.

Two 0.4.0 bugs shipped because nobody ran the installed buildctl on a real project before sign-off. Build the script that does that, for free, with stand-in agents.

## Do

- Add `scripts/release_check.py`. The operator runs it on the host: `python scripts/release_check.py --from <path or git ref> [--project <buildctl repo>] [--with-typescript]`. It uses the standard library only.
- It installs the candidate into a throwaway uv tool folder outside the home folder, on the Python the operator's own buildctl uses. It stops with plain words if that Python, or Node when the Node project runs, sits inside the home folder.
- It builds two tiny projects in temp folders, from fixtures under `scripts/release_check/`. **Python**: one module, one test, one phase whose check is `{python} -m unittest`. **Node**: one module, one test, a `package.json` and a `package-lock.json` with no dependencies, so `npm ci` needs no network, and one phase whose check is `{node} --test`. With `--with-typescript`, a third project adds `typescript` to the lockfile and runs `{npx} tsc --noEmit` before the test. That one downloads packages, and the script says so.
- Each project uses stand-in agents: small scripts under `scripts/release_check/` that buildctl runs in place of Codex and Claude. The implementer makes one fixed change and returns the pinned PHASE_RESULT contract. The reviewer approves in the pinned review contract. Read the contracts from `buildctl/supervisor/`. Don't loosen them for the stand-ins. The stand-ins report usage the way the real CLIs do, so `buildctl costs` has something to print.
- For each project: `git init`, commit, `buildctl trust init`, `buildctl isolation verify`, `buildctl run`. The phase must complete, with a commit and a receipt that `buildctl evidence verify` passes.
- Then it runs `status`, `costs`, `inspect` and `evidence verify`, saves what each prints, and checks that output: dollar amounts have exactly two decimals; no Python traceback; no em dash; no stop code without plain words beside it.
- It prints one line per step, pass or fail, and writes a JSON result with the candidate's commit, each step and the folder of saved output. With `--project`, it also writes the result to that project's control folder as `release-check.json`, for phase 31 to read. It never touches the operator's install or other projects, and it deletes its temp folders unless `--keep` is given.
- The manual gets a short section on running it before a release.

## Tests

This phase runs inside buildctl's gate sandbox, where you can't install packages, start another sandbox or run uv. Don't try. Test the script's parts with fakes: argument handling; refusing a hidden Python or Node; the fixtures are valid (the lockfile parses, the stand-in outputs pass buildctl's own contract validators); the output checks catch each problem on sample text and pass clean text; the result JSON has every step. Mark any test that needs the real sandbox as skipped when `BUILDCTL_TESTS_IN_GATE=1`. The operator runs the real check on the host after this phase.

Write the handoff at `docs/handoffs/PHASE_30.md`, with the exact command the operator should run.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. They hold fake secrets on purpose, and the installed buildctl's secret scan reads every changed file in full and stops the phase. Put new tests in new test files. Never write a literal secret-shaped string (a key, token or `password = "..."` style assignment) in any file; build such test values at run time from pieces.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]` for anything a user would notice. Where the manual describes what you changed, update the chapter and rebuild it with `python docs/build.py` (the page is a declared generated file; the gate rebuilds it and compares).
