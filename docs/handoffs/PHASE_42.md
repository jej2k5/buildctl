# Phase 42 handoff

`buildctl lessons practice import FILE` sends a local Markdown or text
document to the lesson drafting launcher. Import holds the stopped-build lock
and charges the drafting budget. It saves valid practice drafts in the project
control folder. The draft list includes the file name, source section and
general advice flag. Invalid practices are reported and dropped.

Imported drafts omit `decided_by`. The lesson parser accepts this only in
practice draft mode. Approval assigns the final ID, date and operator name.
Shared imports record their destination when queued. Apply takes the project
and shared checkout locks before writing files. Run approval and apply from
the project where you imported the practices.
