# Phase 18 handoff

Phases with specialist picks reserve the combining call with the other review calls. Buildctl validates the partial reports before the combining reviewer sees them. The reviewer checks dependencies between areas and returns the phase verdict. The standard reducer still checks open findings and approvals.

`buildctl/supervisor/combining_review.py` takes partial reviews and an outline. Chunked review can use this function after its partial reports are validated. Buildctl merges the report by `claim_key` and keeps each original finding in the register for debate and later reviews.

The receipt includes the combining call, its verdict and the finding IDs and specialist labels for each merge. Phases without specialist picks still use a single generalist call.
