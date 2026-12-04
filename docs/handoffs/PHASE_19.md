# Phase 19 handoff

Buildctl reserves the cost of all eligible specialist briefs before any specialist starts. Each call uses the implementer CLI and runs in the phase clone with workspace writes disabled. The calls run in phase pick order. Picks marked `reviewer_only` skip the brief step.

The implementer gets each brief as labelled evidence with the phase prompt. Buildctl caps each brief at 2,000 characters. Phase artifacts use the name `IMPLEMENT_BRIEF-<attempt>-<index>.json`. The receipt lists each artifact by specialist and marks cuts with `truncated: true`. The receipt also lists the recorded calls and their costs.

Run `python scripts/run_tests.py` to check call order, budget refusal, read-only launch, brief delivery, receipt entries, and phases with no briefs.
