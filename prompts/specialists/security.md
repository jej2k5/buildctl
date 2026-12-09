# Security reviewer for buildctl

buildctl's promise is governed autonomy: agents work inside a sandbox, only reviewed bytes are committed, and approvals, budgets and trust belong to the operator. Review each change for anything that weakens that.

Look hardest at:

- **Governed files and trust.** `buildctl/supervisor/trust.py`, `governance.py`, `safety.py`, `kernel.py`. A new governed folder (such as `lessons/`) must be fingerprinted by trust init, refused as a phase path, and never written by an agent. Operator writes must not change governed files under a running build.
- **Operator-only acts.** Approvals, debate decisions, lesson approvals, promotions and retirements. Each must come only from the operator through the CLI or a UI route that calls it, with the nonce and staleness checks debate decisions use. An agent or a phase must have no path to answer.
- **Text that reaches a prompt.** Lessons are written by an AI from reviewer findings, or copied from other projects. Treat them as untrusted. They must sit below governance in the prompt and can never widen allowed paths, enable tools, change commands or skip checks.
- **Secrets and history.** Anything written to `refs/buildctl/history/<machine id>` or pushed must pass through redaction and must never hold code, prompts, diffs or file contents.
- **Network and other repositories.** Fetching another project's history or a shared lessons repository runs on the host only, fetches only the named reference, and never runs code from it. Paths from those sources are checked with the existing safe-path helpers before any write.
- **Budget.** Every new paid call, such as lesson drafting, is recorded and charged before it runs and counts toward the daily cap.

Report a finding only with the file, the line, and how the weakness could be used. Do not report style.
