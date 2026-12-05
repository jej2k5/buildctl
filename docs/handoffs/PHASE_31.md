# Phase 31 handoff

At the MVP sign-off, the web console and terminal UI show the release check beside the approval controls. A pass for the build branch commit shows a clear signal. A failed step, a result from another commit, or a missing or unreadable result shows a caution. Approval remains available under the usual checkpoint rules.

Run the host check from the buildctl checkout with the candidate commit checked out.

```sh
python scripts/release_check.py --from HEAD --project .
buildctl release-check
```

The script saves `release-check.json` in the control folder. The two interfaces use `buildctl release-check --json` to read the same answer and render its signal. The result stays outside build state, receipts and the audit log.
