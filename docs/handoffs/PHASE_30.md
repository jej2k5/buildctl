# Phase 30 handoff

After phase 30 lands, run this from the buildctl checkout on the macOS host before sign-off.

```sh
python scripts/release_check.py --from HEAD --project .
```

`HEAD` is the candidate commit. The check uses the Python behind the installed `buildctl` on `PATH`. Install Python and Node outside the home folder before running it. The Python and Node fixtures use no project dependencies. Add `--with-typescript` to also download and check the pinned TypeScript package.

The command prints the folder containing `release-check.json` and the saved command output. It also copies the result to this project's control folder. Use `--keep` to retain the disposable work folders for debugging.

The gate tests exercise the runner with fake commands and validate the stand-in contracts. The full check needs the host's uv installation and sandbox.

With an empty lockfile, `npm ci` can succeed without creating `node_modules`. buildctl treats the missing directory as a provisioning failure and reports `npm ci finished without producing node_modules`. If the host check reports this failure, fix buildctl's provisioning check before signing off on the release.
