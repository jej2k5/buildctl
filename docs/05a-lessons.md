## Lessons {#lessons}

Lessons carry a fix or an operator's decision into future work. Each one
says what to do and gives the reviewer something to check. A practice
records a house rule you decide.

You decide what goes in `lessons/`. Agents never write that folder.
A lesson only adds guidance. It cannot change allowed paths, tools,
commands or checks. Builds use only lessons from the pinned copy.

### Your first lesson {#first-lesson}

1. [Write a practice](#write-a-practice) for a house rule, or [approve a draft](#approve-lesson-drafts) that came from a repeat finding.
2. Run `buildctl lessons pending` to see what is waiting. Run `buildctl lessons apply` while the build is idle, paused or at a checkpoint.
3. Review and commit the files. [Pin the new commit](#apply-and-pin-lessons) and check the sandbox before continuing the build.
4. Look for the lesson ID in a matching call's receipt. Use `buildctl lessons list` or the console's **Lessons** view after more phases run.

### See project history {#project-history}

buildctl records findings, debate results and stop reasons on a Git reference
for each machine. When buildctl publishes a phase with receipts, it also tries
to push that machine's redacted history.

Run `buildctl lessons history` to see which machines recorded phases and when.
If older phases are missing, run `buildctl lessons backfill` on the machine
that still has their build state. Run it while the build is idle, paused or
waiting at a checkpoint. Drafting and lesson trends use the history from all
machines. See [Trust and the sandbox](#trust-pins) for fetch and backfill details.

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

Run `buildctl lessons drafts` to read the drafts and their evidence.
Each draft uses a provisional lesson ID and date. Interrupted calls remain visible in the phase's
agent calls. Run `buildctl lessons draft` to try failed or interrupted
calls again. Each retry reserves a new charge. Requests that returned
malformed output or no lesson stay discarded.

### What qualifies for a draft request

buildctl fetches project history from all machines before looking for repeat
problems. Two different phases must record the same kind of finding and a
paid fix round for it. buildctl compares the finding's claim key and claim
after stripping details such as file paths and line numbers.

Draft requests and declines are kept in the `lessons/` area of buildctl's
control folder. A declined group stays closed when buildctl checks history
again.

### Approve drafts {#approve-lesson-drafts}

When you decide a debate in buildctl, add a note to queue an approved
project lesson. The lesson follows the paths in the findings. Its wording
comes from your answer and note. The findings and the agents' last
positions appear as evidence. A decision without a note creates a draft
for you to review. Agent agreements leave the lesson list unchanged.

Open **Lessons** in the web console or terminal UI. Each draft shows the
lesson text, its scope and the evidence behind it. Choose **Decide** to
approve, edit and approve, or decline. Edit the draft Markdown for a
revised approval. If buildctl says the draft changed, review the refreshed
draft before deciding again.

The same screen lists lessons waiting to be applied. **Apply pending
lessons** appears when there are pending entries and buildctl allows apply.
Use **Refresh lessons** in the terminal to check again.

Run `buildctl lessons drafts --json` to get a draft's `id` and `nonce`.
Pass both to `buildctl lessons decide DRAFT approve --nonce N` or use
`decline` to close the draft. If the draft changed, list it again and
review it before deciding. If the supervisor holds the build lock, wait
for it to stop and try again. Add `--note TEXT` to record why you decided.
To edit a draft, save its Markdown in a file and pass `--edit FILE`
with `approve`. buildctl checks the edited file and keeps the original
evidence. It assigns the lesson ID and decision date on approval.

### Write a practice {#write-a-practice}

To write a practice, run
`buildctl lessons practice new --title TEXT --body FILE --check TEXT`.
The file holds the Markdown body. Optionally pass space-separated values
to `--paths`, `--languages` and `--roles`. The defaults are all paths,
all languages, and the implementer and reviewer roles. The practice
records your Git `user.name`, or your login name if Git has no name.
Use `--shared --checkout PATH` to write directly to a separate shared
lesson checkout while it is stopped.

### Import house rules {#import-house-rules}

To import house rules, run `buildctl lessons practice import FILE`.
Use a UTF-8 Markdown or text file with a `.md`, `.markdown` or `.txt`
extension and a size of at most 200 KB. Choose a file outside `lessons/`.
The build must be stopped. Import uses the same Claude Code setup and
daily budget as lesson drafting.

Claude splits the document into practice drafts. The draft list shows the
source file and section and flags rules Claude considers general engineering
advice. buildctl reports drafts that fail validation. Review each draft
before approving it. Approval records your Git `user.name` or login name.
To import into a shared lesson checkout, add `--shared --checkout PATH`.
Approve and apply shared imports from the project where you imported them.
Both builds must be stopped when you apply.

### Apply and pin lessons {#apply-and-pin-lessons}

Approved lessons, including debate rulings with a note, and project
practices wait in the control folder.
Use `buildctl lessons pending` to list them and `buildctl lessons apply`
to write them to `lessons/` when the build is idle, paused or at a
checkpoint. The files stay uncommitted. Commit the changes and run
`buildctl trust init --to <sha> --confirm <sha>` to pin the new commit.
Until then, `buildctl run` and `buildctl resume` refuse to continue.
When only lessons changed, pinning at a checkpoint keeps completed phases,
phase attempts and spending. Approve the refreshed checkpoint, then run
`buildctl isolation verify` and continue with `buildctl run`.
If another pinned file changed, follow the checkpoint instructions from
`buildctl trust init`.
Use `--json` on `drafts` or `pending` for the list and apply availability,
and on `decide` or `apply` for the result or refusal reason.

### Lessons in discovery, build and review calls {#lessons-in-build-and-review-calls}

When you start discovery, the interview includes matching `discover`
lessons after its rules. New drafts read project lessons and the configured
shared copy from the checkout. Amendments read lessons from the trusted
snapshot. Discovery matches against the project's files and their extensions.
The proposal's `docs/DISCOVERY_PROVENANCE*.json` records the lesson receipt.

Each implementer call gets matching lesson titles and instructions from the
pinned copy. Each reviewer gets matching checks with their full lesson IDs.
The implementer matches paths the phase allows and files already changed.
The reviewer matches paths covered by the call. Both use file extensions from
the phase's allowed paths and the changes visible to the call to match languages.
Specialist reviewers get checks for their named role and for the reviewer
role. They match languages and paths using only their routed files.
Specialist briefs get instructions for their named role and reviewer checks
for files in both the phase and specialist scopes.
Lessons follow project governance in the prompt. The reviewer flags any
lesson that tries to loosen buildctl's rules.

Set `limits.max_lesson_chars` in `build.yaml` to change the per-call cap.
The default is 6000 characters. The cap includes the section heading and
instructions. Lessons with more matching path patterns come first.
`**` and `any` add no specificity. When those counts tie, lessons with
fewer languages come first, then more recent decision dates. A lesson is
left out if its full entry does not fit.

Each receipt lists the delivered IDs and the IDs left out by the cap.
When a project lesson and a shared lesson both match the call and have
the same title or check after lowercasing and removing punctuation, the
project lesson wins. The receipt's `superseded` field maps the shared ID
to the project ID. If the pinned copy's source or commit differs from the
pinned configuration, buildctl leaves out shared lessons and records
`shared_copy: off_pin` in the receipt.
Project history also records the IDs delivered to each call. A reviewer
cites a lesson by starting the finding's rationale with its full ID.
Use `Lesson L-4.` or `Lesson S-sample-4.` before explaining the finding.
History records that ID with the finding.

### See how lessons are working

Use `buildctl lessons list` and `buildctl lessons show L-4` to read the
working tree's root `lessons/` folder. Add `--repo PATH` to either
subcommand to read a different folder.

`buildctl lessons list` fetches the project's history from its remote and
includes entries from every machine. The first entry that records delivery
of a lesson marks when it was pinned for these counts. Before that entry,
findings match the lesson's evidence using the repeat-finding rule. From
that entry on, findings count when they match the evidence or cite the
lesson's ID.

The list shows how many findings came before and after pinning. It says
whether the problem is still recurring, fading, or gone. A problem is
gone when it appeared before pinning and the count after pinning is zero.
A lower positive count after pinning means fading. A positive count at
least as high as the count before pinning means still recurring.
These counts show what changed after pinning. They cannot show what caused it.
Each count shows how many problems were
caught on first review or after a fix round. Older findings may have
unknown review timing.

A lesson is flagged after 60 days without a delivery or citation. A
citation is overruled when its finding is dismissed, including when the
operator rules against it in a debate. Three or more overrulings flag the
lesson if they account for more than half its citations. Practices show
only deliveries, citations, and overrulings.

Open **Lessons** in the web console or terminal UI. Under **Project and
shared lessons**, each entry shows its trend, counts and any retirement
flags. Choose **Refresh lessons** to read the latest history and suggestions.

Use `buildctl lessons list --json` for the same counts and flags in the
`measurement` field. If the history fetch fails, the list still shows the
lessons. In JSON, `measurement` is null and `measurement_unavailable` gives
the reason. To use one project's history with a folder of lessons, run
`buildctl --repo PROJECT lessons list --repo FOLDER`. With only the folder
option, the list reads the lesson files without project history.

### Retire a lesson

On either Lessons screen, choose **Retire…** beside an active lesson.
Enter a reason and choose **Queue retirement**. The retirement appears
under **Waiting to be applied**. Use **Apply pending lessons** when it
becomes available.

Run `buildctl lessons retire ID --reason TEXT` to queue a retirement.
Review it with `buildctl lessons pending` and apply it with
`buildctl lessons apply` when the build is stopped. Apply marks a project
lesson retired. For shared lessons, it writes a project record under
`lessons/retired/` that preserves the shared copy and its pin.
Commit the changes and pin the new project commit.

### Share lessons across projects {#shared-lessons}

Use a separate Git repository to share lessons. Review and commit lessons
there, then sync a specific commit into each project that uses them.

#### Manage the shared project list

Run `buildctl lessons projects add --checkout PATH` from the project to
register. buildctl uses the project's history ID and short name. It uses
the project's Git remote as the fetch address, or the project's directory
if there is no remote. Set `--fetch ADDRESS` to use a different address
and `--label TEXT` to give the project a display name.

Use `buildctl lessons projects list` to see the short names and labels.
Use `buildctl lessons projects remove NAME` to remove a project by short
name. For all three commands, `--checkout PATH` takes precedence over
`BUILDCTL_LESSONS_CHECKOUT`, which takes precedence over a local
`lessons.shared.source` path.

Fetch addresses can use HTTPS, SSH or a local path. Relative fetch paths
start at the project root when adding a project. Use paths without
parent steps or symbolic links. buildctl removes credentials from HTTPS
addresses and keeps SSH logins. Review and commit the changes to
`projects.json` in the shared checkout when ready.

#### Share a project lesson

Run `buildctl lessons promote L-12 --checkout PATH` to write a copy in the
shared checkout. The new ID combines the project short name and lesson
number, such as `S-sample-12`. The copy keeps the original scope and
evidence. If the ID already exists, buildctl leaves that file in place.
Review and commit the new file yourself.

Run `buildctl lessons suggestions --json` to see project lessons with
matching paid fix findings in another listed project. buildctl checks
each address and fetches only the history references into temporary bare
caches in its state folder. Each suggestion includes evidence from both
projects and a nonce tied to that evidence and checkout.

Run `buildctl lessons suggestions decide ID approve --nonce N --checkout PATH`
with the ID and nonce from the listing. Approval writes the lesson into
the shared checkout with the matching evidence. Use `decline` to dismiss
the suggestion. buildctl remembers declines. If the nonce is stale, list
suggestions again. These commands use the same checkout defaults as the
project list commands.

On either Lessons screen, **Suggestions to share** shows the proposed
shared ID and the findings from each project. Choose **Approve sharing**
to write the lesson to the shared checkout, or **Decline** to dismiss
the suggestion. The UI uses the same default checkout as the CLI.
If you use `BUILDCTL_LESSONS_CHECKOUT`, set it before starting the UI.
After approving, review and commit the lesson in the shared checkout.

#### Sync a shared lesson pin

Set `lessons.shared.source` and `lessons.shared.commit` in `build.yaml`.
The source can be an HTTPS or SSH Git address or a local path. Relative
paths start at the project root. Use the full 40-character commit SHA.

Run `buildctl lessons sync` while the build is idle, paused or waiting at
a checkpoint. buildctl fetches on the host and reads the pinned commit
without a checkout. It validates the shared repository layout and every
lesson before replacing the files in `lessons/shared/`. The copy includes
active lessons that match the project's file paths and languages.
Commit the changes yourself and run `buildctl trust init` on the new
commit. The build refuses to resume until you do both.

Run `buildctl lessons status` to see whether the working copy is missing,
matches its pin or is off its pin. The command also compares the configured
commit with the source's HEAD. A different HEAD is reported as behind.
To update, review the new commit, change the pin and sync again.

### Lesson file format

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
