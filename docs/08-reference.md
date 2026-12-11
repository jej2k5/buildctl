## Reference {#reference}

### Commands {#commands}

Global flags: `--repo <path>` (must be the repository toplevel), `--dry-run`, and `--request-id <id>` for a caller that needs to know what its command did. See [Request identity](#request-identity). `--dry-run` makes `bootstrap` do nothing and refuses `start`, `run` and `phase`.

`start`, `run` and `phase` create the build state first if it does not exist, as `bootstrap` does. `retry`, `approve`, `reconcile` and `debate decide` only re-arm the build: nothing runs until the next `start`, `run` or `phase`.

{.wide .anchors prefix=cmd-}
| Command | What it does |
|---|---|
| `start` | Run every incomplete phase in order. |
| `run --until <N or milestone>` | Run up to phase N, or a milestone named in `build.yaml`. |
| `phase <N>` | Run one phase. Refused if it is already complete. |
| `status` | State, current phase, any pending approval or grant (with its nonce), and today's spend. |
| `pause` | Stop starting new work. Refused while a run holds the state lock, so it takes effect between runs. |
| `resume` | Allow it again. |
| `approve --nonce <n>` | Approve the pending checkpoint. The nonce comes from `status`. |
| `debate decide --nonce <n> --answer <answer>` | Settle a debate the agents could not, at [DEBATE_AWAITING_DECISION](#DEBATE_AWAITING_DECISION), or one an interactive arbiter left for you, at [DEBATE_REQUIRES_HUMAN](#DEBATE_REQUIRES_HUMAN). The answer is `finding-stands`, `code-stands` or `own`; `--text` carries your ruling (required for `own`) or a note. The nonce comes from `status`. The next `start` resumes the same attempt. |
| `retry` | Try again after an ordinary failure. Starts a fresh attempt. `--authorize-extra-attempt --nonce <n>` buys exactly one more pass past an exhausted ceiling. Use `--extra-phase-cost-usd <amount> --nonce <n>` at [PHASE_COST_LIMIT](#PHASE_COST_LIMIT). At a checkpoint the repository has moved under, it reissues the checkpoint for the current tree instead; see [CHECKPOINT_REQUIRED](#CHECKPOINT_REQUIRED). |
| `reconcile --operation <id> --action <action>` | Settle an agent call whose outcome is unknown. The action is `accept-output` (keep what it left) or `authorize-retry` (discard it and pay for a new call). |
| `reject --phase <n> --confirm <n>` | Discard a committed phase that has not merged, such as one waiting at a `merge_policy: human` checkpoint. Its branch is renamed `build/phase-<n>-rejected-<attempt>`, not deleted, so its receipt stays verifiable. The next run builds a fresh attempt from the integration branch. `--reason` goes in the audit log. Refused once the phase is on the integration branch; use `reopen` then. |
| `reopen --phase <n> --confirm <n>` | Take a completed phase back so a fresh attempt redoes it, for a phase recorded as done that was not. Nothing is reverted: the next attempt starts from the integration branch. Refused while later phases are complete or the build is not idle. |
| `trust init --to <sha> --confirm <sha>` | Pin the governed files at that commit, this buildctl, and each role's executable. |
| `trust show` | Show what is pinned. |
| `isolation verify` | Probe the sandbox and record that it passed. The record is bound to the trusted snapshot, this host and the sandbox policy. Runs, `bootstrap` and `buildctl-drafts` refuse to start once it is over 24 hours old or its binding no longer holds. |
| `auth check` | Confirm both agent CLIs are logged in. |
| `skills add <folder>` | Copy an installed skill folder, such as `~/.claude/skills/impeccable`, into `skills/<name>/` and record where it came from. `--exclude <glob>` leaves out files too large or machine-specific to commit (repeatable); `--name` renames it. Touches only the working tree. See [Skills](#skills). |
| `skills status` | Each declared skill, and whether its recorded source has changed since it was copied in. |
| `skills sync <name>` | Copy a skill in again from its recorded source. Commit and `trust init` to use it. |
| `lessons list` | List project lessons with history counts and trends. Use `--json` for the counts and flags. See [Lessons](#lessons). |
| `lessons show <id>` | Show an entry's scope, reviewer check and decision record. |
| `lessons sync` | Copy matching shared lessons at the configured commit while the build is stopped. |
| `lessons projects` | Manage the projects that share lessons. |
| `lessons projects add [--checkout PATH] [--fetch ADDRESS] [--label TEXT]` | Add this project to the shared lesson list. |
| `lessons projects remove NAME [--checkout PATH]` | Remove the project with this short name from the shared lesson list. |
| `lessons projects list [--checkout PATH]` | Show the short names and labels in the shared lesson list. |
| `lessons promote <id>` | Write a project lesson in the shared checkout for review and commit. Use `--checkout PATH` to choose the checkout. |
| `lessons suggestions` | Show lessons with matching findings in another listed project. Use `--json` for the evidence and decision nonces. |
| `lessons suggestions decide <id> <answer> --nonce N` | Use `approve` or `decline` with the suggestion's current nonce. Use `--checkout PATH` to choose the checkout. |
| `lessons status` | Compare the working copy to its pin and the pin to the source's HEAD. |
| `lessons draft` | Check project history for repeated paid fix rounds and draft pending lessons while the build is stopped. See [Draft lessons](#draft-lessons). |
| `lessons drafts` | Show drafts waiting for a decision and the evidence for each one. Get the decision nonce with `--json`. |
| `lessons decide <draft> <answer> --nonce N` | Use `approve` or `decline`. Approved lessons wait for apply. |
| `lessons pending` | List entries waiting for apply and report whether apply is allowed. |
| `lessons apply` | Write pending lessons and retirements to the project's working tree while the build is stopped. |
| `lessons retire <id> --reason TEXT` | Queue a lesson retirement for apply. |
| `lessons practice` | Use `practice new --title TEXT --body FILE --check TEXT` to write a practice or `practice import FILE` to draft practices from a document. See [Approve drafts and write practices](#approve-lesson-drafts) for scope and shared checkout options. |
| `lessons history` | Show the phases recorded by each machine for this project, with machine IDs, labels and newest dates. |
| `lessons backfill` | Record missing phase history from this machine's saved build state. |
| `bootstrap` | Create the build state. Requires fresh isolation conformance. |
| `validate` | Check `build.yaml` and list each phase's specialist picks when a roster is configured. |
| `inspect` | The full read model as one JSON document: state, phases and their specialist picks, trust, isolation, budget, the stop and its meaning, and every action with the conditions that allow or lock it. Read-only. |
| `release-check` | Show whether the host release check passed for the build branch commit. Use `--json` for the status and message as JSON. Read-only. |
| `audit --after <seq>` | Audit events after a sequence number, as JSON. `--limit` caps how many. `--request <id>` keeps only the events that request caused. |
| `request show <id>` | What became of a `--request-id` request: `accepted`, or `terminal` with its outcome. Exits 1 with `not_accepted` if it never landed. Read-only; needs no trust. |
| `costs` | Show call counts, flat reservations, reported dollars and tokens by phase, with totals. |
| `evidence show <commit>` | Print a commit's receipt: every attempt, each agent call and its actions. Works on any clone with the branch. |
| `evidence verify <commit>` | Check a commit's receipt on any clone: no sandbox, trust or state needed. Reports `verified`, `verified_with_flags`, `verified_by_tree`, `no_receipt` or `failed`, and what it did not prove. `--records <dir>` also checks full records against their hashes. |
| `evidence prune --phase <n> --confirm <n>` | Delete a phase's full records. Its receipt stays, but its hashes then show only that a record existed. Nothing prunes automatically. |

### Request identity {#request-identity}

An orchestrator that runs buildctl for you needs to know what its command did, even if its own process dies mid-call. Pass `--request-id <id>` (1 to 128 letters, digits, `.`, `_`, `:` or `-`, starting with a letter or digit) to any command that changes build state: `start`, `run`, `phase`, `pause`, `resume`, `retry`, `approve`, `debate decide`, `reconcile`, `reopen`, `reject` and `evidence prune`. Other commands refuse the flag rather than ignore it, and so does `--dry-run`. The build must be bootstrapped first.

1. `request_accepted` is written under the state lock before the command does anything. No record means it never took effect, and resending the same id is safe.
2. Every audit event the command causes carries `request_id`.
3. `request_terminal` records the outcome when the command returns: `ok`, `escalated` (with the stop code) or `error`.
4. The same id with the same arguments never runs twice. buildctl prints `{"duplicate": true, "request": ...}` and exits 0 if it finished ok, 2 if it finished otherwise, or 3 if it is still accepted with no outcome. The same id with different arguments is refused.

The request record is authoritative; the exit code is the command's own. If buildctl cannot take the lock to record the outcome within 30 seconds, the command's result stands, the request stays `accepted`, and stderr says the outcome was not recorded.

Accepted with no terminal record means the command is still running, or was interrupted with an unknown outcome. Read `audit --request <id>` and reconcile; never replay it under a new id on that evidence alone. `inspect` reports the contract as `identity_contract.version` (currently 1), so a caller can refuse a buildctl without it.

### Configuration {#config}

{.wide .anchors prefix=config-}
| Key | Meaning |
|---|---|
| `limits.max_phase_attempts` | Attempts a phase may start before [PHASE_ATTEMPTS_EXHAUSTED](#PHASE_ATTEMPTS_EXHAUSTED). |
| `limits.max_review_format_attempts` | Malformed review reports tolerated before [REVIEW_FORMAT_ATTEMPTS_EXHAUSTED](#REVIEW_FORMAT_ATTEMPTS_EXHAUSTED). |
| `limits.max_semantic_review_attempts` | Reviews of one phase before [SEMANTIC_REVIEW_ATTEMPTS_EXHAUSTED](#SEMANTIC_REVIEW_ATTEMPTS_EXHAUSTED). |
| `limits.max_debate_rounds` | Debates one phase may hold. A strategic finding after the last one stops at [REVIEW_BLOCKED](#REVIEW_BLOCKED). |
| `limits.max_debate_turns` | Turns in one debate when `roles.arbiter.mode` is `debate`, both sides together. Optional; default 6, at least 2. |
| `limits.max_review_file_bytes` | Largest changed text file the reviewer is shown whole. Optional, defaults to 100000, and must be at least 1000. A larger edit can reach review as a diff within the same limit. Declared generated files that match at the gate are exempt. See [UNREVIEWABLE_DELTA](#UNREVIEWABLE_DELTA). |
| `limits.max_lesson_chars` | Maximum characters in the lesson section of each discovery, implementer, reviewer or specialist prompt. Optional, defaults to 6000, and accepts a nonnegative whole number. See [Lessons](#lessons). |
| `limits.max_phase_minutes` | Wall-clock limit for one attempt, before [PHASE_DEADLINE_EXCEEDED](#PHASE_DEADLINE_EXCEEDED). |
| `limits.max_daily_cost_usd` | The daily budget, in UTC days. |
| `limits.max_phase_cost_usd` | Optional dollar cap per phase across all attempts. Counts reservations and top-ups. Omit it to run without a phase cost cap. |
| `limits.max_consecutive_failures` | Stops in a row before [MAX_CONSECUTIVE_FAILURES_EXHAUSTED](#MAX_CONSECUTIVE_FAILURES_EXHAUSTED). |
| `limits.max_specialists_per_phase` | Maximum number of specialist picks per phase. Defaults to 6. Use 0 to disallow picks. |
| `lessons.draft.command` | Claude Code CLI path and optional `--model NAME`. Omit `lessons.draft` to leave drafting off. |
| `lessons.draft.cost_usd` | Dollars reserved per lesson draft against the daily cap. |
| `lessons.shared.source` | HTTPS or SSH Git address, or a local path relative to the project. |
| `lessons.shared.commit` | Full 40-character commit SHA for the shared lesson copy. |
| `operation_cost_usd` | Estimated cost of each paid call (`implementation`, `review`, `remediation`, `debate`, `debate_turn` when the arbiter's mode is `debate`, and `documentation` and `documentation_remediation` when documentation is on), reserved before the call runs. |
| `operation_cost_usd.review_specialist` | Estimate for one specialist review. Required to run a phase that picks specialists. Buildctl reserves every review in the round before starting any of them. |
| `operation_cost_usd.review_combine` | Estimate for the combining review. Required to run a phase that picks specialists. Buildctl reserves it with the other review costs. |
| `roles.reviewer.disable_prompt_cache` | Set to `true` to disable Claude Code prompt caching for one-shot reviews. Defaults to `false` and lets the CLI use its usual cache behavior. Validation refuses `true` with other review CLIs. [Claude Code environment variables](https://code.claude.com/docs/en/env-vars) |
| `operation_cost_usd.implement_brief` | Estimate for one specialist brief. Required when a phase picks a specialist whose `reviewer_only` is false. |
| `documentation.mode` | `off` (the default, and the same as leaving the section out), `optional` or `required`. See [Documentation](#documentation). |
| `documentation.paths` | The files the documenter may change: exact paths, prefixes ending in `/`, or globs such as `docs/**`. Required when on. They join every phase's allowed paths. Governed files inside them stay read-only; paths that reach `build.yaml`, `prompts/` or `templates/` are refused. |
| `documentation.changelog` | Optional. The changelog file, inside the documentation paths. A user-visible change needs a new entry under the unreleased heading. |
| `documentation.unreleased_heading` | The changelog heading new entries go under. Default `Unreleased`. |
| `documentation.forbidden_phrases` | Phrases a documentation file may not gain, matched without case, for example `production-ready`. |
| `documentation.forbid_em_dash` | `true` by default: a docs pass that adds an em dash is sent back. Em dashes already in a file don't count. Set `false` to allow them. |
| `documentation.max_attempts` | Times the documenter may be sent back in one attempt before [DOCUMENTATION_ATTEMPTS_EXHAUSTED](#DOCUMENTATION_ATTEMPTS_EXHAUSTED). Default 3. |
| `documentation.brief` | Optional governed file with the docs' structure and voice, given to the documenter. Default `prompts/documentation.md` when it exists. |
| `roles.documenter` | Optional, and only when documentation is on. Same keys as the other roles. Left out, the documenter runs as the implementer with the lineage `documentation-v1`. `buildctl validate` warns when it shares the reviewer's model family. |
| `python.extras` | Optional. Names of `[project.optional-dependencies]` groups `{python}` gates also install, such as `["dev"]` for pytest. Same bound rules as the main dependencies. |
| `python.constraints` | Optional. A governed constraints file (list it in `governance_documents`). A requirement it bounds from above may be unbounded in `pyproject.toml`. Passed to pip as `-c`. |
| `python.direct_references` | Optional. Exact `name @ https://...whl#sha256=<hash>` entries a manifest may use: pre-built wheels pinned by hash. Git and source URLs are refused. |
| `demo.command` | Optional. The argv that starts the product on fictional data for a [recorded demo](#demos), serving on `{port}`; `{python}` is the drafts tool's Python. It runs in a copy of the milestone's commit, sandboxed with loopback only and no credentials. |
| `demo.url` | The page to open, `http://127.0.0.1:{port}/...` or `http://localhost:{port}/...`. Default `http://127.0.0.1:{port}/`. |
| `demo.ready_pattern` | Optional. A regex whose first group is the URL to open, read from the command's output, for a URL with a token. Without it, the recorder waits for the port to accept. |
| `demo.scenario` | The committed scenario to record. Default `docs/demo/scenario.json`. |
| `demo.timeout_seconds` | How long the demo may take to start serving, 10 to 900. Default 120. |
| `demo.viewport` | `[width, height]` of the recording, 320 to 3840. Default `[1280, 800]`. |
| `skills.<name>.path` | A skill folder in the repository, holding a `SKILL.md` whose front matter has `name: <name>` and a description. Default `skills/<name>`. Declared folders are governed: `trust init` pins their exact bytes and agents cannot change them. See [Skills](#skills). |
| `roles.*.skills` | Skills that role's agent gets on every call, for the implementer, reviewer or documenter. The reviewer gets only skills listed for it. A documenter left out of `roles` takes the implementer's list. Supported for `claude` and `codex` commands. |
| `phases[].skills` | Extra skills for one phase, by role: `{"implementer": [...], "reviewer": [...], "documenter": [...]}`. |
| `specialists` | Optional roster keyed by specialist name. `trust init` pins the roster and its brief files. |
| `specialists.<name>.paths` | The paths the specialist covers. Uses the same exact paths, directory prefixes and globs as `allowed_paths`. |
| `specialists.<name>.brief` | A file under `prompts/specialists/`. |
| `specialists.<name>.skills` | List of declared skill names. Defaults to an empty list. |
| `specialists.<name>.reviewer_only` | Set to `true` for a specialist that only reviews. Defaults to `false`. |
| `specialists.<name>.reason` | Why the project needs this specialist. |
| `governance_documents` | Files beyond the fixed governed set that `trust init` pins and agents may not modify. Required; may be `[]`. |
| `generated` | Optional list of generated files and their commands. See [Generated files](#generated-files). |
| `git.remote` | The remote phase branches are pushed to when `push` is on. |
| `git.push` | Push the phase branch instead of fast-forwarding the integration branch locally. `push`, `create_pr` and `merge` are required, and each must be `true` or `false`. |
| `git.create_pr` | Open a pull request for the pushed phase branch, with the `gh` CLI. |
| `git.merge` | Request a squash auto-merge of that pull request, for phases whose `merge_policy` is `auto`. |
| `git.integration_branch` | The branch fast-forwarded after each phase. Default `main`. Fast-forward only: if it has commits the phase lacks, buildctl stops instead of merging. |
| `roles.*.command` | The argv for each agent. `{prompt}` and `{output}` are substituted. What a command must include depends on its CLI. A `codex` command with `auth_mode: host_cli` needs `--ignore-user-config`, in any role, and as reviewer may not set a `--sandbox` mode that writes. A `claude` reviewer with `host_cli` needs `--no-session-persistence` and `--tools`, with no mutation tool such as `Bash`, `Edit` or `Write`. A `claude` implementer or documenter needs `--permission-mode bypassPermissions` and cannot use `host_cli`; see [Swapping the roles](#swap-roles). While recording is on, `codex` needs `--json` and `claude` needs `--output-format stream-json --verbose`; see [Setting it up](#evidence). Every `claude` command also runs with `--setting-sources project,local` unless it sets its own, so your personal Claude Code settings, skills, plugins and `CLAUDE.md` never reach a role. |
| `roles.*.network` | Whether the agent has network access in the sandbox. Must be `true` with `auth_mode: host_cli`, because the CLI calls its provider's API. |
| `roles.*.auth_mode` | How the agent authenticates: `host_cli` (your CLI login; macOS only), `environment` (the named variables) or `none`. |
| `roles.*.credential_env` | The `*_API_KEY` or `*_TOKEN` variables an `environment` agent receives. Must be empty otherwise. |
| `roles.reviewer.vendor` | Reviewer identity every review report must echo back exactly. |
| `roles.reviewer.model_family` | Reviewer identity every review report must echo back exactly. |
| `roles.reviewer.prompt_lineage` | Reviewer identity every review report must echo back exactly. |
| `roles.reviewer.protocol_version` | Must be `buildctl-review-v2`. |
| `roles.reviewer.context_documents` | Governed files the reviewer gets as architecture context. Required; may be `[]`. |
| `roles.reviewer.review_prompt` | Optional. Your own governed review criteria, appended to the built-in review prompt. They cannot change its verdict or coverage rules. |
| `roles.implementer.remediation_prompt` | Optional. Your own governed remediation prompt. |
| `roles.arbiter.mode` | `debate`: Codex and Claude debate the findings inside the build, and you decide only what they cannot settle. See [Debates](#debates). `interactive`: debates stop for you to decide, in the console or with `debate decide`. See [DEBATE_REQUIRES_HUMAN](#DEBATE_REQUIRES_HUMAN). Any other value: the arbiter's own command rules on the findings in one call. |
| `milestones` | Names for `run --until`. |
| `checkpoints.before_phases` | Phases that need your approval before they start. |
| `checkpoints.mvp_completion` | The phase after which the build stops for your sign-off. |
| `phase_defaults.required_files` | Files that must exist after the implementer finishes. `{phase}` becomes the phase number, here and in `allowed_paths`. |
| `phase_defaults.commands` | Acceptance commands, each an argv array run sandboxed with no network. |
| `phase_defaults.invariants` | Named rules the reviewer checks every change against. |
| `evidence.recording` | `"on"` (the default) or `"off"`. On records every agent call and seals a receipt for each commit, and needs the event flags in each role's command (`--json` for `codex`; `--output-format stream-json --verbose` for `claude`). Off turns all of that off. See [What agents did](#evidence). |
| `phase_defaults.claude_review_required` | Whether the phase must pass review. |
| `phase_defaults.debate_on_architecture_disagreement` | Whether architectural findings go to a debate. |
| `phase_defaults.max_remediation_attempts` | Remediation laps per attempt. Past it, a failed gate or an agreed debate decision stops at [REMEDIATION_ATTEMPTS_EXHAUSTED](#REMEDIATION_ATTEMPTS_EXHAUSTED), and a review finding at [REVIEW_BLOCKED](#REVIEW_BLOCKED). A fix round that repeats the same gate failures stops at [REMEDIATION_NO_PROGRESS](#REMEDIATION_NO_PROGRESS). |
| `phase_defaults.merge_policy` | `auto`, or `human` to wait for approval before integrating. |
| `phase_defaults.allowed_paths` | The only paths a phase may change. |
| `phases` | The ordered list of phases, each with `number`, `name` and `prompt`. |
| `phases[].acceptance` | Per-phase overrides of any `phase_defaults` key. |
| `phases[].specialists` | Optional list of picks. Each pick has a roster `name` and a non-empty `reason` for using that specialist in the phase. |
| `phases[].documentation` | `false` skips the documentation step for that phase, for test-only or tooling changes. Default `true`. |

#### Environment settings

| Variable | What it does |
|---|---|
| `BUILDCTL_MACHINE_LABEL` | Optional text label for this machine. Spaces and Unicode are allowed. buildctl removes control characters and applies history redaction, then keeps up to 80 characters in each history entry, including entries pushed to the remote. |

### Generated files {#generated-files}

Use `generated` to declare which command produces each file. For example, `docs/build.py` produces the manual page. Add this key inside the `build.yaml` object.

```json
{
  "generated": [
    {"path": "ui/buildctl_ui/web/docs/index.html", "command": ["python3", "docs/build.py"]}
  ]
}
```

Each path must be a unique file path relative to the repository. Leave out globs, directories and files pinned by `trust init`. Each command is a non-empty array of strings and can start with `{python}`, as gate commands can.

Leave out `generated` or set it to `[]` if you have no files to declare. Buildctl validates the declarations and `trust init` pins them as part of `build.yaml`. A phase may change a declared file only within its allowed paths. When a declared file changes, its command runs in a scratch copy with all declared files restored to the phase base. The gate compares SHA-256 digests and records the command and both digests. See [GENERATED_FILE_MISMATCH](#GENERATED_FILE_MISMATCH) for failures.

The gate stops if the command fails, leaves out the output, or writes different bytes. When a docs writer runs, its gate checks the generated files again. For matching outputs, review coverage says `rebuilt_and_matched`. The reviewer and evidence receipt get the rebuild command and both digests.

Rebuilds use the same offline sandbox as acceptance commands. Generators that need the network must wait for the network allowlist.

### Words on screen {#screen-words}

The console, stop messages and agent-written summaries use plain words. Commands, flags, `build.yaml` keys, JSON fields and history log events keep their internal names, listed in this reference. This table maps one to the other.

| Internal name | On screen |
|---|---|
| escalation, `human_escalation` | stop, stopped |
| escalation code | a plain sentence, with the code after it |
| operation | agent call |
| `reconcile --action accept-output` / `authorize-retry` | keep its output / run it again |
| operation with status `unknown` | an agent call that may or may not have finished |
| generation | state version |
| nonce | one-time code (filled in by the console) |
| delta | the change |
| governed files | pinned files |
| `trust init`, trust anchor | pin this commit, the pinned commit |
| trusted snapshot | pinned copy |
| isolation conformance, `isolation verify` | sandbox check, check the sandbox |
| extra-attempt grant, `--authorize-extra-attempt` | one extra try |
| ceiling, `*_EXHAUSTED` | limit reached |
| lever | action |
| gates | tests |
| remediation, lap | fix, fix round |
| verdict `PASS` / `REMEDIATE` / `DEBATE` / `HUMAN_ESCALATION` | passed / asked for fixes / wants a debate / wants you |
| finding status `still_open` / `unverified` / `resolved` | still open / not checked / fixed |
| treatment `fix` / `debt` / `debate` / `human` / `accept_risk` | fix now / fix later / debate / needs you / risk accepted |
| artifacts | files the agents wrote |
| cost ledger | spending record |
| audit chain, `audit.jsonl` | history log |
| `bootstrap` | create the build |
| documenter | docs writer |
| arbiter | judge |
| Line view, Ledger view | Progress, History |
