# Phase 1 handoff

`build.yaml` accepts an optional `generated` list of output paths and argv commands. `validate_config` checks each declaration. `trust init` also checks for directories in the commit because the pinned copy contains only governed files.

Phases 2 and 3 can read `config["generated"]` from the existing trusted config. Each entry has a `path` and a `command`. Omission loads as an empty list. Gates and review still handle declared files as before.

Kernel tests cover the declaration rules and check that a phase cannot add an entry by editing `build.yaml`. The reference shows how to declare the manual page.

All nine declaration tests and eight manual tests passed. The full suite reported the same six failures and six errors on the unchanged source. This environment blocks sandbox setup and loopback binds, and its temporary directory sits under `.factory-runtime/` inside the repository.
