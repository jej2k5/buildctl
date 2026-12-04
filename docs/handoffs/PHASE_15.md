# Phase 15 handoff

Buildctl reads the specialist roster from `build.yaml` and validates each phase's picks. A phase can pick up to six specialists by default. Each pick names a roster entry and gives a reason.

`trust init` pins the roster with `build.yaml` and hashes each declared brief's exact bytes from the commit. A changed brief in the pinned copy stops a trusted load. Existing configs without specialists keep their snapshot digest for the same commit.

`buildctl inspect` and `buildctl validate` show the picks and their reasons when a roster is configured. The three specialist price keys can be recorded in `operation_cost_usd`. This phase introduces no specialist calls or charges.
