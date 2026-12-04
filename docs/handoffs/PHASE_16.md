# Phase 16 handoff

The supervisor uses the phase's pinned specialist picks and the same path rules as `allowed_paths`. A path can go to several specialists. Paths without a match go to the generalist. Buildctl checks every delta entry against review coverage and stops with `REVIEW_COVERAGE_GAP` if an entry has no covered assignment.

Each `REVIEW_ROUTING-<attempt>-<review>.json` artifact records the delta, routing, coverage and outline. The receipt includes the routing for the committed phase attempt. The routing lists planned assignments. The generalist still reviews the full delta in one call using the existing review protocol.

The outline lists every changed file. It finds enclosing Python classes and functions and changed module assignments with the standard library AST. For JavaScript and TypeScript it recognizes declarations and common brace-delimited bodies. Files without recognized symbols have an empty symbol list.

Phase 17 can use the routing and outline to dispatch the specialist calls. The generalist review and commit checks still run through the existing supervisor path.
