# Phase 48 handoff

Run `buildctl lessons promote L-12 --checkout PATH` to copy a project
lesson into the shared checkout. The shared ID keeps the local lesson
number and uses the registered project name when available. The command
refuses to replace an existing file. Review and commit the file yourself.

`buildctl lessons suggestions --json` returns a `suggestions` list with
`id`, `lesson_id`, `shared_id`, `title`, `evidence` and `nonce` on
each row. Evidence includes the project identity, machine, phase, attempt
and matching finding. Use `suggestions decide ID approve|decline --nonce N`
with the same checkout. Approval adds the matched findings to the promoted
lesson's evidence. Declines are stored alongside draft declines.

The Lessons screens can use these CLI commands in the next phase.
