# Phase 0 handoff

`CHANGELOG.md` records the hand-built work since 0.2.0, the first two versions, and the start of self-hosting at milestone 0.3.0. `tests/test_changelog.py` checks the title, version headings, section names, and absence of em dashes.

## Sources for 0.2.0

- The release date and Linux entry come from [the Linux isolation plan](../planning/linux-isolation.md). It records the 2026-10-14 release and says buildctl refuses to run when the host fails the isolation probe.
- The phase prompt dates `buildctl-discover` v1 to 2026-10-07 and describes its roadmap drafting.
- The phase prompt dates the first buildctl manual to 2026-10-07.
- The phase prompt dates the public release under the Apache License 2.0 to 2026-10-12.
- The phase prompt names `v0.2.0`. That tag already exists in the checkout and points to the 2026-10-14 Linux isolation merge.

The changelog leaves out changes beyond the phase prompt's list, including the roadmap updates in PRs #28 and #30. The work since 0.2.0 remains under Unreleased.
