# Phase 3 handoff

Review evidence now gives the declared rebuild command and both SHA-256 digests for each matching generated file. The reviewer receives no file contents for that path and reviews source changes as usual. The review report uses `rebuilt_and_matched`, and the evidence receipt lists matches under each gate that recorded them.

A failed generated check still stops at `GENERATED_FILE_MISMATCH` before review. If a documenter runs, review uses the gate result from after its edits. Large undeclared files still stop at `UNREVIEWABLE_DELTA` when their contents or diff cannot be reviewed.

The implementer prompt now says to keep new hand-written files under `limits.max_review_file_bytes` and split modules before they exceed it. The stop guide, review chapter, configuration reference, changelog, and rendered manual describe the new behavior.

All four new tests passed through `scripts/run_tests.py`. The full suite reported the same six failures and six errors on the untouched phase base. Nested sandboxes and loopback binds fail in this environment. The writable temporary directory is inside the checkout. The manual passed `python3 docs/build.py --check`.
