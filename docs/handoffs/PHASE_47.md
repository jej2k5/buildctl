# Phase 47 handoff

Run `buildctl lessons projects add --checkout PATH` from a project to
register it. The command uses the history ID and the short name from
`lessons.name` when set. The Git remote supplies the default fetch
address. Use `--fetch` and `--label` to set the address and display name.

`buildctl lessons projects list` shows short names and labels. Run
`buildctl lessons projects remove NAME` to remove a project. Each command
uses the checkout flag first, then `BUILDCTL_LESSONS_CHECKOUT`, then a
local shared source. Review and commit the changes to `projects.json`
yourself.

Phase 48 can use `shared_checkout` and `read_project_registry` to find
the checkout and read its project list. Validate each fetch address again
with the history fetch helper before fetching.
