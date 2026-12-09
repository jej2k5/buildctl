## Lessons {#lessons}

Use `buildctl lessons list` and `buildctl lessons show L-4` to read the
working tree's root `lessons/` folder. To inspect a folder directly, run
`buildctl lessons list --repo PATH` or `buildctl lessons show L-4 --repo PATH`.
These commands only read files. Commit any operator edits and run
`trust init` to pin them. A phase cannot change files in the root
`lessons/` folder.

Each lesson records what went wrong, what to do instead, and what a reviewer
can check. Save one entry per Markdown file, with its full ID as the filename.
For example, save this entry as `lessons/L-4.md`.

```markdown
---
id: L-4
title: Keep file modes in the review
kind: lesson
status: active
applies_to:
  languages: [python]
  paths: ["buildctl/"]
  roles: [implementer, reviewer]
decided: 2026-12-06
evidence:
  - project: buildctl
    phase: 34
    kind: regression
    ref: tests/test_git_file_modes.py
check: Check that mode-only changes appear in the review.
---
A content digest missed executable bit changes. Include the mode in review.
```

Front matter starts and ends with `---`. Use plain values or JSON
double-quoted strings. Keep the indentation shown above and use bracketed
lists for scope. Quote wildcard paths such as `"**"`. Comments, extra fields
and other YAML syntax are refused. A lesson needs at least one evidence item.
For an operator's house rule, use `kind: practice` and replace the evidence
with `decided_by` containing the operator's name. Both kinds require a
`decided` date in `YYYY-MM-DD` form.

Use `active` or `retired` for `status`. Scope roles are `discover`,
`implementer`, `reviewer` and `specialist:<name>`. Language matching uses file
extensions. Use `any` for all languages or paths. Lessons cannot change the
build's allowed paths, tools, commands or checks.

The project's root `lessons/` accepts `L-*.md` files and two subfolders.

- `lessons/shared/` holds the pinned shared entries as `S-*.md`.
  Its `source.json` records `source` and the full `commit` SHA.
- `lessons/retired/` holds records named after shared IDs, such as
  `S-sample-4.json`. Each record has an `id` and a `reason`.
  A record removes that ID from the project lesson set.

A separate shared repository keeps `S-*.md` entries in its own `lessons/`
folder and its project registry in `projects.json` at the root. Retired
entries stay in place with `status: retired`. A shared ID includes the
project short name, as in `S-sample-4`. Set `lessons.name` in `build.yaml`
to override the last part of the project ID. Start with a lowercase letter
or digit and use only lowercase letters, digits and dashes. Each short name must be unique in the
shared project registry.

### What qualifies for a draft request

buildctl fetches project history from all machines before looking for repeat
problems. Two different phases must record the same kind of finding and a
paid fix round for it. buildctl compares the finding's claim key and claim
after stripping details such as file paths and line numbers.

Draft requests and declines are kept in the `lessons/` area of buildctl's
control folder. A declined group stays closed when buildctl checks history
again.

### Draft lessons from paid fix rounds {#draft-lessons}

Add `draft` to the top-level `lessons` section of `build.yaml`. Omit it
to leave drafting off.

```json
"lessons": {
  "draft": {"command": ["claude", "--model", "sonnet"], "cost_usd": 1}
}
```

Use the Claude Code CLI path and, if needed, `--model` with a model name.
buildctl adds the remaining flags. Pin the commit again and verify the
sandbox after changing the settings.

When a phase finishes, buildctl checks for repeat findings and drafts any
pending requests before the next phase. At the MVP checkpoint, buildctl
stops for approval before drafting. Run `buildctl lessons draft` while
the build is stopped to process pending requests. The call uses the reviewer's
sign-in and network settings. Claude receives the findings and fix
summaries for one request. It starts in an empty read-only workspace
with tools, MCP servers and personal settings disabled.

buildctl records the call and reserves `cost_usd` against the daily cap.
A higher reported cost adds the difference. If the reservation would go
over the cap, the request stays pending for a later run. The audit log
records budget skips, failed calls and malformed results.
Draft charges are assigned to the latest phase in the request's evidence.
`buildctl costs` shows the ledger charge for lesson drafting below that
phase's usage totals.

Look for draft text in `lessons/requests.json` inside buildctl's control
folder. Each draft uses a provisional ID and date. The draft stays there
for operator review. Interrupted calls remain visible in the phase's
agent calls. Run `buildctl lessons draft` to try failed or interrupted
calls again. Each retry reserves a new charge. Requests that returned
malformed output or no lesson stay discarded.
