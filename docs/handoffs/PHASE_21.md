# Phase 21 handoff

The discovery gate uses buildctl validation to reject unknown specialist picks, picks without a reason, and phases over the configured limit. Drafts with those errors can still render so the gate can report them. The gate also reports each unused roster entry.

The roadmap review protocol asks for a HIGH finding when a brief tries to loosen a rule. It asks for a finding when a phase can touch authentication, the sandbox, secrets, networking or governance code and picks no security specialist. The session view uses the existing check output, and reviewer findings use the existing discovery record.

The specialist config shape is unchanged. The manual and changelog describe the new checks.

`/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` passed all 87 discovery tests and all 75 UI tests. The kernel suite reported six failures and twelve errors. The drafts suite reported two loopback bind errors. The kernel results include denied loopback binds, denied sandbox launches, temporary-directory failures, and two documentation gate tests. `docs/build.py --check` passed.
