import json
import unittest
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation
from buildctl.supervisor.combining_review import combine_reviews
from buildctl.supervisor.review import REVIEW_PROTOCOL_VERSION
from tests import test_generated_review as generated
from tests import test_parallel_specialist_review as parallel


class CombiningReviewTests(unittest.TestCase):
    setUp = parallel.ParallelSpecialistReviewTests.setUp
    run_phase = parallel.ParallelSpecialistReviewTests.run_phase

    def test_combining_pass_overrides_partial_hold(self):
        supervisor = self.phase_run.supervisor
        (supervisor.root / "partial-hold").touch()
        with self.assertRaises(generated.ReachedCommit):
            self.run_phase()

    def test_combining_hold_overrides_partial_pass(self):
        supervisor = self.phase_run.supervisor
        (supervisor.root / "combine-hold").touch()
        with self.assertRaisesRegex(HumanEscalation, "REVIEW_BLOCKED"):
            self.run_phase()
        output = supervisor.control_root / "artifacts" / "phase-1" / "REVIEW_COMBINE-1-1.json"
        self.assertEqual(json.loads(output.read_text())["verdict"], "REMEDIATE")

    def test_no_picks_use_only_the_generalist(self):
        run = self.phase_run
        run.phase.specialists = ()
        run.config["operation_cost_usd"].pop("review_combine")
        with patch.object(run.supervisor, "_agent_operation", side_effect=[
            {"status": "complete"}, {},
        ]) as operation, self.assertRaisesRegex(HumanEscalation, "REVIEW_FORMAT_ATTEMPTS_EXHAUSTED"):
            run.supervisor._run_phase(run.state, run.phase)
        self.assertEqual([call.args[2] for call in operation.call_args_list], ["implement", "review-1"])


class PartialReviewTests(unittest.TestCase):
    def test_partials_can_come_from_chunks(self):
        binding = dict(governance_sha="governance", snapshot_digest="snapshot", base_sha="base",
                       phase=1, delta_id="delta", evidence_digest="evidence", reviewer={})
        partials = [{"chunk": 1, "verdict": "REMEDIATE", "findings": [], "coverage": []}]
        outline = [{"path": "example.py", "symbols": ["example"]}]

        def review(payload):
            self.assertEqual(payload, {"partial_reviews": partials, "review_outline": outline})
            return {**binding, "schema_version": 2, "protocol_version": REVIEW_PROTOCOL_VERSION,
                    "attempt": 1, "verdict": "PASS", "findings": [], "coverage": []}

        result = combine_reviews(partials, outline, review, {**binding, "coverage": set()}, {}, "snapshot")
        self.assertEqual(result["verdict"], "PASS")
