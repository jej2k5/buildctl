# Phase 32 handoff

buildctl 0.4.1 is dated 2026-12-05. Phases 29 to 32 ran after the milestone setup merge `134f596`. There were no settings-only commits on the build branch after that merge.

## User-visible changes

- `4dde945` made startup and `buildctl isolation verify` refuse a Python hidden from the sandbox when checks use `{python}`. It also made `buildctl costs` print dollars to the cent.
- `fd7ac1b` made a check launch failure stop the phase at `GATE_ENVIRONMENT_FAILURE` before a paid fix round.
- Phase 29 added startup and isolation checks for missing or hidden Node tools. It extended the environment stop to machine failures during setup and to launch failures during generated-file rebuilds.
- Phase 30 added a host release check that tests an installed candidate on disposable Python and Node projects and saves command output and a JSON result.
- Phase 31 added the release check result to MVP sign-off in the web console and terminal UI. The same result is available through `buildctl release-check`.
- Phase 32 set the package versions to 0.4.1, added the release to the changelog, and rebuilt the manual.

Before signing off, run the release check from the candidate checkout on the host.

```sh
python scripts/release_check.py --from HEAD --project .
```

Add the release cost to the release notes by hand.
