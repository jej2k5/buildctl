# Phase 11 handoff

Terminal widget lookups now share one guard. It returns when the screen or widget is absent. The Progress and activity highlight timers check that their widgets are still attached before updating them.

The refresh worker reads the model off the UI thread. It queues the render on the UI loop only while the app is running. The Plan, Progress, Stop and Setup renderers check again after waiting for old widgets to be removed.

The regression tests call renderers and handlers before mount, after widget removal and after shutdown. A second test closes 20 app instances with a model read still in progress.

## Verification

The manual was rebuilt with `/Users/Shared/buildctl-gate/bin/python docs/build.py`. The generated page passed `docs/build.py --check`.

The suite ran with `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py`.

| Run | Exit | Kernel | UI | Drafts | Discover |
| --- | --- | --- | --- | --- | --- |
| 1 | 1 | 6 failures, 4 errors | 71 passed | 2 errors | 75 passed |
| 2 | 1 | 6 failures, 4 errors | 71 passed | 2 errors | 75 passed |
| 3 | 1 | 6 failures, 4 errors | 71 passed | 2 errors | 75 passed |

All three runs passed the UI suite, including the activity highlight test and the two new lifecycle tests. The full command exited 1 each time with the same failures recorded in the Phase 10 handoff. Two documentation gate tests failed. The repository resolution test used a temporary directory inside the checkout. The remaining kernel failures and both draft errors involved denied sandbox launches or loopback binds.

To verify a full pass, rerun on a host with a writable temporary directory outside the checkout and permission to start the test sandboxes and bind to loopback.
