# Phase 20 handoff

Discovery records the roster through `propose_specialist` and `remove_specialist`. Resubmit a name to edit its entry. `set_phase_specialists` replaces the picks for one phase by phase ID. Removing an entry clears its picks in the same record event.

The interview includes templates for frontend, data, security, and tests. Finalize writes the roster and picks to `build.yaml` and briefs to `prompts/specialists/`. The same proposal digest covers all these files.

The draft roadmap shows one attempt's extra cost. It adds the picked reviews, one combining review, and briefs for picks that advise the implementer. It assumes the ordinary review remains in the round. Configure the rates in the base passed to `buildctl-discover start --base`.

The discovery tests cover edits, removals, rejected picks, estimates, kernel validation, and the pre-specialist proposal bytes. Run them through `python scripts/run_tests.py`. Phase 21 adds specialist checks to the roadmap review.
