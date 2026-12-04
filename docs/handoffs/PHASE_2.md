# Phase 2 handoff

The gate rebuilds each changed file declared in `build.yaml`. Each command gets a scratch copy with every declared output restored to the phase base. The sandbox denies access to the original phase workspace and to the network.

The gate result records the path, command, and both SHA-256 digests. A failed command, a missing write, or different bytes stops the phase at `GENERATED_FILE_MISMATCH`. The documentation gate repeats the check after the documenter runs. Phase 3 can read successful `generated_file` entries from `GATE_RESULT-*.json` and `DOC_GATE_RESULT-*.json`.

Scratch copies omit Git metadata. Generators that need network access depend on the planned network allowlist.

The generated-file tests passed through `scripts/run_tests.py`. The full suite reported the same six failures and six errors on the phase base. This environment blocks nested sandboxes and loopback binds. Its writable temporary folder sits inside the checkout. The rebuilt manual passed `docs/build.py --check`.
