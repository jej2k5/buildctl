## Guarantees and limits {#limits}

### What buildctl guarantees {#guarantees}

- **Agents never touch your repository, state or budget.** They work in a disposable clone with no remote, and buildctl alone copies their output in.
- **Commits preserve reviewed bytes and executable bits.** A change to an executable bit alone needs review and must be on an allowed path. If the workspace changes after review, the phase stops with [DELTA_CHANGED_AFTER_REVIEW](#DELTA_CHANGED_AFTER_REVIEW).
- **Pinned files stay pinned.** No phase can change `build.yaml`, prompts, templates or governance documents.
- **Nothing runs under rules you didn't pin.** buildctl reads pinned files from its pinned copy, so a change in your working tree has no effect until you pin the new commit. A changed buildctl or agent program stops buildctl until you do.
- **Lessons only add guidance.** Only the operator writes or applies lesson files. Agents cannot edit them. Builds receive lessons only from the pinned copy. Lessons cannot change allowed paths, tools, commands or checks.
- **Reservations respect spending limits.** buildctl checks the daily cap and any applicable phase cap before reserving a call. A reported cost above the reservation can take spending past a cap.
- **A crash is accounted for.** Every step is recorded before and after it runs. An agent call that may or may not have finished stays that way until you settle it: keep its output, or run it again.
- **Every state change is recorded.** The audit log is hash-chained, so editing or removing an event breaks the chain and buildctl refuses to load the state.

### What it does not guarantee {#non-guarantees}

- **That the code is correct.** The review is adversarial, not a proof. Your acceptance commands are the only executable check.
- **A compliance-grade record.** The history log is tamper-evident, not signed or externally anchored.
- **Your real cost.** The budget uses reservations from `operation_cost_usd` and adds charges when agents report higher costs. The Reported column uses dollars supplied by agents. Codex reports tokens. A phase with Codex calls shows a partial dollar figure when another call reports dollars, or “not reported” when no call does.
- **That a lesson is correct or caused an improvement.** An AI writes drafts. Your approval is the check. “Fading” and “gone” describe changes in finding counts after pinning. Those counts cannot establish a cause.

### Current limitations {#limitations}

- Project build history is unsigned. When history is pushed to a public repository, it is public.
- A shared lesson repository is trusted at the exact commit configured in `lessons.shared.commit`. Review that commit before syncing its lessons.
- On Linux, the host must allow unprivileged user namespaces. Stock containers do not, so buildctl refuses to run in them. See [Running on Linux](#linux).
- Receipts are not signed. `evidence verify` shows a receipt matches its commit, not that nobody with your machine rewrote it first.
- "I ran the tests" stays agent-reported. buildctl does not trace processes inside the sandbox, so it can only check an agent's reported writes against what changed.
- [Recorded demos](#demos) have limits of their own. Recording works on macOS only for now; Linux refuses, because Chrome cannot run inside the offline sandbox. On macOS, Chrome runs on your machine, held to the demo by a dead proxy rather than a sandbox. The demo itself runs sandboxed with loopback only, and `isolation verify` checks that mode. You write each scenario by hand, no agent checks the frames, and recording needs a local Chrome, plus `ffmpeg` for the GIF.
- A role with network access reaches the whole network, on macOS and Linux alike. There is no per-host allowlist yet.
- Only `codex` and `claude` are understood as roles' CLIs. Either can fill either role ([Swapping the roles](#swap-roles)), but a Claude implementer or documenter must log in with a token from `claude setup-token`, not your CLI session. A role can't switch CLIs by itself when one hits its usage limit, and a phase can't override a role.
- Dependency provisioning for acceptance commands covers Python (`pyproject.toml`, `{python}`) and Node with npm lockfiles (`package-lock.json`, `{node}`/`{npm}`/`{npx}`). Yarn and pnpm lockfiles are not supported. Node installs run with network on, so a package's install script can reach the network, though not your home folder.
- With `arbiter.mode` set to anything but `interactive` or `debate`, the arbiter command only receives `{prompt}` and `{output}`. A command that uses `{phase}`, `{review}` or `{rounds}` fails. Use `debate` or `interactive`.
- A debate always has two sides, Codex and Claude, and cannot be steered while it runs. You decide only at the end, if they do not agree.
- Deciding a debate is in the web console and the CLI. The terminal UI shows the stop and points to them.
- After you rule that the code stands, a reviewer that raises the same claim again with a non-`PASS` verdict stops the phase at `REVIEW_BLOCKED`. The reviewer is told which claims you ruled on, so this should be rare.
