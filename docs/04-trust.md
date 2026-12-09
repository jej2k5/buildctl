## Trust and the sandbox {#trust}

buildctl refuses to run under rules or code you haven't accepted. You accept them by pinning a commit.

### What pinning a commit locks {#trust-pins}

`buildctl trust init --to <sha> --confirm <sha>` takes a full 40-character commit SHA, typed twice. In the console this is Pin this commit. It pins three things:

- **The pinned files at that commit:** `build.yaml`, `AGENTS.md`, `CLAUDE.md`, everything under `prompts/` and `templates/`, every file in `governance_documents`, and every declared [skill](#skills) folder, byte for byte with its executable bits. buildctl reads them from its own read-only pinned copy, never from your working tree, and fails the phase if an agent changes any of them.
- **The installed buildctl itself:** its version and a digest of every file in the package.
- **Each role's agent program,** by path and hash: the implementer and the reviewer, the documenter when documentation is on, and the arbiter when it runs its own command. An `interactive` or `debate` arbiter has no program of its own.

`buildctl trust show` prints what is pinned.

`trust init` automatically validates and pins the root `lessons/` folder. The
`governance_documents` list takes individual files. See [Lessons](#lessons).

buildctl writes receipts and phase history itself, outside the rule that only reviewed bytes are committed. Each machine saves phase history on its own Git reference. It contains redacted findings, debate results, attempt summaries and stop reasons. buildctl removes quoted code blocks and diff lines and keeps prompt artifacts out of the record.

buildctl saves history when a phase attempt ends. Approval, a debate ruling, an unsettled agent call or a publication retry can continue the same attempt. When buildctl publishes a phase with receipts, it also tries to push the machine's history. A history failure is logged as `history_write_failed`. Phase and receipt publication and operator actions can still proceed. Set `BUILDCTL_MACHINE_LABEL` to give the machine a short label. The reference uses a random ID saved in buildctl's state folder.

Run `buildctl lessons history` in a project to see which phases each machine recorded and the date of its newest entry. buildctl fetches this project's history on the host over HTTPS, SSH or a local path. It stores fetched entries in separate tracking references so your unpushed entries stay intact. If the fetch fails, history shows the entries already in this repository and warns that they may be out of date.

Run `buildctl lessons backfill` to record missing history from this machine's build state, including old copies with a suffix after the state folder's hash. It skips unreadable copies and prints their folder names. It saves what the state and recorded artifacts still hold. It skips phases that already have entries and keeps the new entries local. Run it when the build is idle, paused or waiting at a checkpoint. If the fetch fails, restore access to the remote and run backfill again.

### When to pin again {#retrust}

Run `trust init` again after you:

- change any pinned file. The change only takes effect once you pin the new commit.
- upgrade, reinstall or edit buildctl. Until you do, buildctl refuses to start and shows both digests.
- upgrade the `codex` or `claude` CLI. Until you do, the next call to it stops at [AGENT_OPERATION_FAILED](#AGENT_OPERATION_FAILED) with `<ROLE>_EXECUTABLE_INTEGRITY_FAILURE`.

The console (`buildctl-ui`), `buildctl-drafts` and `buildctl-discover` are separate packages, outside buildctl's own digest, so updating them never needs a new `trust init`. `buildctl-drafts make` still runs under the reviewer's pinned program and needs a sandbox check from the last 24 hours.

### The sandbox check {#isolation}

`buildctl isolation verify` tests the sandbox on this machine and saves the result. In the console this is Check the sandbox. It spends nothing.

Runs, `bootstrap` and `buildctl-drafts` refuse to start once that result is over 24 hours old. The result is also tied to this machine, the sandbox policy and the pinned copy, so run `isolation verify` again after any `trust init` that changed pinned files or followed a buildctl upgrade.

On macOS the sandbox is `sandbox-exec`. On Linux it is bubblewrap, and the result also records its version and digest, so run `isolation verify` again after a bubblewrap upgrade too.

### What the sandbox holds {#sandbox}

- Agents work in a disposable clone with no remote.
- Each agent call and gate command gets its own writable temporary folder outside the workspace and repository. `TMPDIR`, `TMP` and `TEMP` point to it. buildctl removes it when the command finishes, even when it fails. If buildctl cannot create or write to the folder, it names the location and stops before starting the command.
- Test commands run with no network. Without network, nothing in the sandbox can reach a Unix socket on the host either, such as the Docker daemon or an SSH agent.
- A [recorded demo](#demos) runs in loopback mode: it may serve on a loopback port for the recorder and reaches nothing, neither your machine's other local services nor the internet. `isolation verify` probes this mode too.
- Agent output is checked before a single byte reaches your repository: only allowed paths that aren't pinned files are copied, and the copy must match what the reviewer saw.
- The build's state, history log and spending record live outside your repository, where agents can't read them.
