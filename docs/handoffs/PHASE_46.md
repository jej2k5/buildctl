# Phase 46 handoff

Set `lessons.shared.source` and `lessons.shared.commit` in `build.yaml`.
Run `buildctl lessons sync` while the build is stopped. Commit the copy
in `lessons/shared/` and run `buildctl trust init` on the new commit before
resuming.

`buildctl lessons status` compares the working copy with the configured
pin and checks the source's HEAD. Delivery uses the trust snapshot
and leaves out a copy that differs from its pin. Receipts map duplicate
shared IDs to the winning project IDs in `lessons.superseded`.

The shared repository format accepts `projects.json` at the root.
The project registry commands belong to phase 47.
