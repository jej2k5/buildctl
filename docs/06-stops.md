## When it stops {#stops}

buildctl stops whenever it can't go on safely. `buildctl status` and the console's Stop view say what happened in a plain sentence, with a stop code after it. Each code below says what happened and what clears it.

Some commands take `--nonce <n>`. The nonce is a one-time code buildctl checks so an approval or decision can't be applied to a build that has moved on. `buildctl status` prints it. The console fills it in for you, so you never type it there.

`retry`, `approve`, `reconcile` and `debate decide` only get the build ready again: they clear the stop and leave it idle. Nothing runs until you run `buildctl start` (or `run` or `phase`), or press Start in the console.

The shapes match the console. A diamond is a wait buildctl planned for: nothing failed. A square is a stop: something failed, or a limit was reached and needs your OK for one extra try. A dashed circle is an agent call nobody knows the outcome of yet.

{.stop-index}

### Waiting for you {#stops-waiting}

#### CHECKPOINT_REQUIRED {#CHECKPOINT_REQUIRED signal=caution}

A checkpoint needs your OK before the build goes on. It is one of: a phase listed in `checkpoints.before_phases`, a phase with `merge_policy: human` waiting to merge, or the MVP milestone.

**Clear it:** look at what the checkpoint asks you to check, then approve. `buildctl approve --nonce <n>`, with the nonce from `status`. In the console, Approve checkpoint asks you to type the first 7 characters of the tree hash you looked at. If the build has moved on since the checkpoint was set, buildctl refuses the approval.

**Release check at MVP sign-off.** The web console and terminal UI show whether the host release check passed for the commit at the head of the build branch. A caution means a step failed, the check ran for a different commit, or there is no usable result. You can still approve the checkpoint.

For a buildctl release, run `python scripts/release_check.py --from <candidate-commit> --project .` on the host from the buildctl checkout. Use the commit you are signing off and pass the project root to `--project`. Run `buildctl release-check` from that project to read the same result in the shell.

**If you committed while it waited:** the checkpoint covers the files as they were when it was set, so approve refuses it. Run `buildctl retry`. It sets the same checkpoint again for the files as they are now, and you approve that. Nothing else changes, and no attempt is used. A before-phase checkpoint also takes the current pinned commit, so pinning a new commit at a checkpoint asks for a fresh approval.

**If a phase waiting to merge should not land:** `buildctl reject --phase <n> --confirm <n>` throws away its commit without merging. The next run starts a fresh attempt from the build's branch. Use it when the work is wrong, or when the build's branch moved and the fast-forward merge refuses.

A phase's clock, starting commit and pinned commit are set when work starts, after a before-phase checkpoint clears. A long wait at a checkpoint costs no phase time.

#### DEBATE_REQUIRES_HUMAN {#DEBATE_REQUIRES_HUMAN signal=caution}

The review sent findings to a debate, and it waits for your ruling. This happens with `roles.arbiter.mode: interactive`. buildctl wrote `DEBATE_REQUEST.json` in the phase's `artifacts/phase-N/` directory: the findings to settle, the evidence digest, the exact output format and the `output_path` for the result. The stop detail is the request's path.

**Clear it:** read the findings in the console's Stop view, or the terminal UI's, then answer. Decide the debate offers the same three answers as [DEBATE_AWAITING_DECISION](#DEBATE_AWAITING_DECISION): the finding stands, the code stands, or your own ruling. On the command line, run `buildctl debate decide --nonce <n> --answer <answer>`, with the nonce from `status`. buildctl writes the result to `output_path` for you. Then run `buildctl start`: the same attempt picks up with your ruling, with a fresh phase time limit, and nothing is rebuilt. The ruling becomes an ADR marked `Decided by: operator`.

You can still answer with your own tool (for example `agent-debate`): write a result in the request's format to `output_path`, then run `retry`. `retry` starts a new attempt, so it rebuilds the phase before using your result; deciding in buildctl doesn't. Once a result file exists, `debate decide` refuses rather than write over it.

This stop is a wait, not a failure: it doesn't count toward `max_consecutive_failures`. The debate call is still charged its configured `operation_cost_usd.debate`. History lists the call as failed until the result is used.

#### DEBATE_AWAITING_DECISION {#DEBATE_AWAITING_DECISION signal=caution}

The agents argued over the findings and didn't agree. You decide. With `roles.arbiter.mode: debate`, Codex and Claude [debated](#debates) the findings for `limits.max_debate_turns` turns and neither accepted the other's proposal.

**Clear it:** read the debate in the console's Stop view, or the terminal UI's, then answer. In either, Decide the debate offers three answers. On the command line, `buildctl debate decide --nonce <n> --answer <answer>`, with the nonce from `status`:

- `finding-stands`: the findings stand, and Codex makes the changes they ask for.
- `code-stands`: the code stands. The findings close as `operator_accepted`, and the phase is reviewed once more before it commits.
- `own`, with `--text "<your ruling>"`: Codex builds your ruling.

Then run `buildctl start`. The same attempt picks up, with a fresh phase time limit, and nothing needs pinning again. A ruling becomes an ADR marked `Decided by: operator`, never presented as an agent agreement. `retry` instead throws away the debate along with the attempt.

This stop is a wait, not a failure: it doesn't count toward `max_consecutive_failures`.

#### PHASE_BLOCKED {#PHASE_BLOCKED signal=caution}

The implementer stopped: something the phase needs is missing. Nothing was reviewed or committed. The implementer returned `status: blocked` instead of claiming the work. The stop detail leads with what would unblock it, from the result's `risks` and `architecture_questions`. The full result is in `artifacts/phase-N/`.

**Clear it:** add what's missing, or change the phase prompt, commit, and pin the new commit with `trust init`. Then `buildctl retry`.

This stop is a wait, not a failure: it doesn't count toward `max_consecutive_failures`.

### Stopped {#stops-stopped}

#### REVIEW_BLOCKED {#REVIEW_BLOCKED signal=danger}

The reviewer won't pass this phase yet. It is one of: a `CRITICAL` finding; a serious finding about the design once `limits.max_debate_rounds` debates are used, or with `debate_on_architecture_disagreement` false; a fixable `HIGH` finding once the phase's `max_remediation_attempts` fix rounds are used; or a verdict that doesn't match the findings, such as `PASS` with a blocking finding open. The stop detail says which.

**Clear it:** read the findings in the console's Stop view, or in `artifacts/phase-N/REVIEW_RESULT-<n>.json` in the [state directory](#state). Change the phase prompt or decide the question yourself, then `buildctl retry`.

#### GENERATED_FILE_MISMATCH {#GENERATED_FILE_MISMATCH signal=danger}

A declared output failed its rebuild check. The command failed, did not write the declared file, or wrote different bytes. The stop names the file and shows the first differing lines when available.

**Clear it:** read the gate result in `artifacts/phase-N/`. Fix the generator or its inputs and regenerate the file. If the declared command needs to change, update `build.yaml`, commit, and pin it with `buildctl trust init`. Then run `buildctl retry`.

#### GATE_ENVIRONMENT_FAILURE {#GATE_ENVIRONMENT_FAILURE signal=danger}

The setup step couldn't find or run a tool, or the sandbox couldn't start a check. Buildctl stops before requesting a fix round. The stop detail names the setup step or check and gives the error. A common cause is a tool installed inside the home folder, which the sandbox hides.

**Clear it:** fix the machine. Reinstall the tool outside the home folder, or fix the command in `build.yaml` and pin it with `buildctl trust init`. Run `buildctl isolation verify`, then `buildctl retry`.

#### REVIEW_COVERAGE_GAP {#REVIEW_COVERAGE_GAP signal=danger}

Buildctl stopped before review because some changed files had no covered assignment. The stop detail lists the affected paths.

**Clear it:** check the full list in `REVIEW_ROUTING-<attempt>-<review>.json` in the phase artifacts. Report the routing failure with that artifact.

#### UNREVIEWABLE_DELTA {#UNREVIEWABLE_DELTA signal=danger}

With `claude_review_required` true, buildctl stops here for an undeclared binary file, a new text file over `limits.max_review_file_bytes`, or an edit to a large text file whose diff exceeds that limit. A diff within the limit goes to the reviewer. Declared generated files that match at the gate count as covered at any size. A failed rebuild stops at [GENERATED_FILE_MISMATCH](#GENERATED_FILE_MISMATCH) before review.

**Clear it:** split large hand-written files, declare reproducible generated outputs in `build.yaml`, or raise `limits.max_review_file_bytes`. Pin any configuration change, then run `buildctl retry`.

#### DEBATE_UNRESOLVED {#DEBATE_UNRESOLVED signal=danger}

The debate ended without agreement. With `roles.arbiter.mode: debate` this never happens: an unsettled debate waits at [DEBATE_AWAITING_DECISION](#DEBATE_AWAITING_DECISION) instead.

**Clear it:** decide the question, change the phase prompt, then `buildctl retry`.

#### STALE_DEBATE_RESULT {#STALE_DEBATE_RESULT signal=danger}

The debate result was written for a different phase or starting commit.

**Clear it:** run the debate again for the current request, then `buildctl retry`.

#### AUTHENTICATION_REQUIRED {#AUTHENTICATION_REQUIRED signal=danger}

An agent CLI is logged out.

**Clear it:** log in (`codex login` or `claude auth login`), then `buildctl retry`.

#### DAILY_BUDGET_UNAVAILABLE {#DAILY_BUDGET_UNAVAILABLE signal=danger}

The next agent call would go over today's spending limit, `max_daily_cost_usd`.

**Clear it:** wait until midnight UTC, or raise the limit and pin the new commit. Then `buildctl retry`.

#### PHASE_COST_LIMIT {#PHASE_COST_LIMIT signal=caution}

The next reservation would put the phase above `limits.max_phase_cost_usd`. The detail gives the charge so far and the amount needed for the reservation.

**Clear it:** choose Approve more spending in either console and enter the extra dollars to allow. On the command line, use `buildctl retry --extra-phase-cost-usd <amount> --nonce <n>` with the nonce from `buildctl status`. Each nonce grants the stated extra amount once, to this phase only. The daily cap still applies. Run `buildctl start` to begin a fresh attempt. Charges from earlier attempts still count.

#### ADVANCE_PRECONDITIONS_UNMET {#ADVANCE_PRECONDITIONS_UNMET signal=danger}

The phase passed review, but the spending record or a required approval no longer adds up.

**Clear it:** fix what the detail names, then `buildctl retry`.

#### AGENT_OPERATION_FAILED {#AGENT_OPERATION_FAILED signal=danger}

An agent call failed. The stop detail starts with a detail code, then the reason with any secrets removed. Find the code below. `<ROLE>` is `IMPLEMENTER`, `REVIEWER`, `ARBITER` or `DOCUMENTER`. `<KIND>` is the role, or `DEBATE` for an interactive debate result.

**Clear it:** do what the detail code's row says, then `buildctl retry`.

{.anchors prefix=detail-}
| Detail code | What happened | Clear it |
|---|---|---|
| `<ROLE>_EXECUTABLE_UNAVAILABLE` | The agent CLI isn't where the pinned commit recorded it, or isn't on `PATH`. | Reinstall it, run `trust init` again, then retry. |
| `<ROLE>_EXECUTABLE_INTEGRITY_FAILURE` | The agent CLI changed since `trust init`, usually an upgrade. | Run `trust init` again to pin the new program, then retry. |
| `<ROLE>_SKILL_UNAVAILABLE` | A skill the role or phase names isn't in the pinned copy: it was added after the commit you pinned, or its folder was renamed. | Commit the skill folder, run `trust init` on that commit, then retry. See [Skills](#skills). |
| `<ROLE>_SKILLS_UNSUPPORTED` | The role names skills but its command is neither `claude` nor `codex`, so buildctl doesn't know where that CLI reads skills. | Remove the role's skills, or run it with a supported CLI, then pin again. |
| `<ROLE>_HOST_CLI_UNSUPPORTED` | A Claude implementer or documenter was set to `auth_mode: host_cli`. A Claude login only works with your home folder readable, which a role that writes must not see. | Use `auth_mode: environment` with `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`, pin the commit, then retry. See [Swapping the roles](#swap-roles). |
| `<ROLE>_AUTH_MODE_INVALID` | `roles.<role>.auth_mode` isn't `environment`, `host_cli` or `none`. | Fix `build.yaml`, commit, pin the commit, then retry. |
| `<ROLE>_PROCESS_FAILED` | The agent CLI exited with an error. Its own message follows the colon. | Read that message: a rate limit, an expired login or a model error. Fix it, then retry. |
| `<ROLE>_TEMP_FOLDER_FAILED` | buildctl could not set up a writable temporary folder before launch. The message names the location. | Set `TMPDIR` to a writable folder outside the workspace, repository, build state and host home. Then retry. |
| `<ROLE>_SECRET_OUTPUT` | A credential appeared in the agent's output or result file, so nothing was stored. The detail names where and what kind of credential, never the value. | Rotate that credential. Find out why the agent printed it, then retry. |
| `<ROLE>_MUTATED_WORKSPACE` | The workspace changed during a read-only call: a review, or either side's [debate](#debates) turn. | For the reviewer, check its command still limits it to `--tools Read,Grep,Glob`. For a Codex turn, the sandbox's read-only workspace failed: run `isolation verify`. Then retry. |
| `DEBATE_TURN_INVALID` | A debate turn broke the turn format: no argument, a proposal that doesn't settle exactly the debated findings, or accepting a proposal the other side never made. | Retry. If it repeats, look at the turn in What agents did. |
| `IMPLEMENTER_OUTPUT_SCHEMA_INVALID` | The implementer's `PHASE_RESULT` didn't have the required fields. | Retry. If it repeats, check the phase prompt doesn't ask for another format. |
| `IMPLEMENT_BRIEF_OUTPUT_INVALID` | A specialist returned a brief that buildctl could not read as non-empty text. | Retry the phase. If it repeats, check the specialist's pinned brief for conflicting format requests. |
| `DOCUMENTER_OUTPUT_SCHEMA_INVALID` | The docs writer's `DOC_RESULT` broke its format. The detail says how: wrong keys, an `updated` result with no changes, or a `no_change` result with no reason. | Retry. If it repeats, check `prompts/documentation.md` doesn't ask for another format. |
| `<KIND>_OUTPUT_MISSING` | The agent finished without writing a result. | Retry. If it repeats, check the agent command writes to `{output}` or prints its result. |
| `<KIND>_OUTPUT_EMPTY` | The result file was empty. | Retry. |
| `<KIND>_OUTPUT_INVALID_JSON` | The result wasn't valid JSON. The detail quotes the text near the error. | Retry. If it repeats, check the phase prompt doesn't ask for prose around the JSON. |
| `<KIND>_OUTPUT_NOT_OBJECT` | The result was JSON, but not an object. | Retry. |

A malformed review never stops here: it is retried, and counts toward [REVIEW_FORMAT_ATTEMPTS_EXHAUSTED](#REVIEW_FORMAT_ATTEMPTS_EXHAUSTED).

#### PHASE_DEADLINE_EXCEEDED {#PHASE_DEADLINE_EXCEEDED signal=danger}

The phase ran past its time limit, `max_phase_minutes`.

**Clear it:** `buildctl retry`. The new try gets a fresh time limit.

#### AGENT_RECORD_INCOMPLETE {#AGENT_RECORD_INCOMPLETE signal=danger}

Part of the phase wasn't recorded, so buildctl won't commit it. A record couldn't be written (often a full disk), a stream ended with no final event, a crash left a record open, or a record fails its own internal check. The agent is killed at once, which stops further spending. The flat amount set aside for the call stays booked, and the provider bills what it used. See [What agents did](#evidence).

**Clear it:** fix the cause in the detail, then `buildctl retry`. A retry starts a fresh attempt in a fresh workspace, and the earlier record stays in the receipt, labelled incomplete. If the phase had already committed and only the seal failed, the retry seals it and carries on.

#### DOC_SCOPE_VIOLATION {#DOC_SCOPE_VIOLATION signal=danger}

The [docs writer](#documentation) changed files outside the docs folders. Nothing was reviewed or committed. That means a file outside `documentation.paths`, or a pinned file inside them. The detail lists the paths.

**Clear it:** `buildctl retry`. A retry starts a fresh attempt. If the paths should count as docs, add them to `documentation.paths`, commit, run `trust init`, then retry.

#### DELTA_CHANGED_AFTER_REVIEW {#DELTA_CHANGED_AFTER_REVIEW signal=danger}

What would be committed isn't what the reviewer saw. This should never happen. Nothing was committed.

**Clear it:** find out why before retrying, because a retry starts a fresh attempt and the evidence moves on. In the [state directory](#state), the last `review_reduced` event in `audit.jsonl` holds the `delta_id` the reviewer saw, and `workspace` in `state.json` is the phase workspace that holds what would have been committed. Something changed one of them after review: a process writing into the workspace, or a different `allowed_paths`. Once you know which, `buildctl retry`.

#### STALE_RUN {#STALE_RUN signal=danger}

The last run died between agent calls.

**Clear it:** `buildctl retry`.

#### PHASE_FAILED {#PHASE_FAILED signal=danger}

The implementer gave up on this try. Nothing was reviewed or committed. It returned `status: failed`.

**Clear it:** read what the implementer said in `artifacts/phase-N/`, then `buildctl retry`.

#### UNEXPECTED_FAILURE {#UNEXPECTED_FAILURE signal=danger}

buildctl hit an error it doesn't recognize.

If the detail says `secret-like content in phase path`, the scan found text that looks like a credential. It checks lines the phase added or changed since its starting Git commit, including all lines in a new file. Check the named file and remove any credential the phase added.

**Clear it:** read the detail, fix the cause, then `buildctl retry`.

### Unfinished agent calls {#stops-unknown}

An agent call may or may not have finished. buildctl never guesses. You settle each unfinished call before anything else runs: keep its output, or run it again. On the command line that is `buildctl reconcile`. In the console it is Keep its output or Run it again.

#### UNKNOWN_EXTERNAL_OPERATION {#UNKNOWN_EXTERNAL_OPERATION signal=unknown}

An agent call stopped and buildctl can't tell if it finished. It was started and its outcome was never recorded.

**Clear it:** look at what it left. `buildctl reconcile --operation <id> --action accept-output` keeps the output it left. `--action authorize-retry` throws it away and pays for a new call.

#### OPERATION_TIMEOUT_UNKNOWN {#OPERATION_TIMEOUT_UNKNOWN signal=unknown}

An agent call ran out of time, and buildctl can't tell if it finished.

**Clear it:** look at what it left. `buildctl reconcile --operation <id> --action accept-output` keeps the output it left. `--action authorize-retry` throws it away and pays for a new call.

#### STALE_RUN_UNKNOWN_OPERATION {#STALE_RUN_UNKNOWN_OPERATION signal=unknown}

The last run died while agents were working.

**Clear it:** for each unfinished agent call, keep its output or run it again with `buildctl reconcile --operation <id> --action <accept-output or authorize-retry>`. Then `buildctl start`.

### Limits reached {#stops-ceilings}

This phase hit a limit: too many retries, fix rounds or reviews, or too many failures in a row. `buildctl retry --authorize-extra-attempt --nonce <n>` allows one extra try past that limit, for that phase only, and it's used up when that try starts. In the console it is Allow one extra try. Or fix the cause first.

#### PHASE_ATTEMPTS_EXHAUSTED {#PHASE_ATTEMPTS_EXHAUSTED signal=danger}

A new try would go over `max_phase_attempts`.

**Clear it:** `buildctl retry --authorize-extra-attempt --nonce <n>`, with the nonce from `status`, allows one more try. Or fix the cause first.

#### REMEDIATION_ATTEMPTS_EXHAUSTED {#REMEDIATION_ATTEMPTS_EXHAUSTED signal=danger}

Another fix round would go over the phase's `max_remediation_attempts` for this try, after failing tests or to build an agreed debate decision. When review findings use up the fix rounds, the phase stops at [REVIEW_BLOCKED](#REVIEW_BLOCKED) instead.

**Clear it:** `buildctl retry --authorize-extra-attempt --nonce <n>`, with the nonce from `status`. The retry is a fresh try, and each try counts its own fix rounds, so it gets the full allowance. Or fix the cause first.

#### REMEDIATION_NO_PROGRESS {#REMEDIATION_NO_PROGRESS signal=danger}

The last fix round left the same failing checks and output. buildctl ignores changes such as temporary directory names and run times when it compares the output. The stop detail lists the failing checks and any files it found outside the phase's allowed paths.

**Clear it:** fix the cause, then run `buildctl retry --authorize-extra-attempt --nonce <n>` with the nonce from `buildctl status`. The retry starts a fresh try.

#### DOCUMENTATION_ATTEMPTS_EXHAUSTED {#DOCUMENTATION_ATTEMPTS_EXHAUSTED signal=danger}

The [docs writer](#documentation) was sent back `documentation.max_attempts` times in this try, by failing docs checks or by review findings on the docs, and still didn't clear them. Each send-back is in the history log as `documentation_remediation`, and each check result is in the phase's files as `DOC_GATE_RESULT`.

**Clear it:** read the last check result or review. If the cause is outside the docs writer's reach (a pinned file, a wrong `documentation.paths`), fix it. Then `buildctl retry --authorize-extra-attempt --nonce <n>`, with the nonce from `status`.

#### SEMANTIC_REVIEW_ATTEMPTS_EXHAUSTED {#SEMANTIC_REVIEW_ATTEMPTS_EXHAUSTED signal=danger}

Another review would go over `max_semantic_review_attempts`.

**Clear it:** `buildctl retry --authorize-extra-attempt --nonce <n>`, with the nonce from `status`, allows one more review. Or fix the cause first.

#### REVIEW_FORMAT_ATTEMPTS_EXHAUSTED {#REVIEW_FORMAT_ATTEMPTS_EXHAUSTED signal=danger}

The reviewer's report was rejected as malformed `max_review_format_attempts` times. Each rejection's reason is in the history log as `review_format_rejected`.

**Clear it:** read the reasons, fix the review prompt if it caused them, then `buildctl retry --authorize-extra-attempt --nonce <n>`, with the nonce from `status`.

#### MAX_CONSECUTIVE_FAILURES_EXHAUSTED {#MAX_CONSECUTIVE_FAILURES_EXHAUSTED signal=danger}

The build stopped `max_consecutive_failures` times in a row. The count runs across phases, and resets when a phase finishes or an extra try is allowed. Waits don't count. This code replaces the code and detail of the stop that ended the run of failures, so read `buildctl audit` for the earlier stops.

**Clear it:** fix what keeps failing, then `buildctl retry --authorize-extra-attempt --nonce <n>`, with the nonce from `status`. Allowing it also resets the count.
