import json
import unittest
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation
from buildctl.supervisor.evidence import build_manifest
from buildctl.supervisor.review import REVIEW_PROTOCOL_VERSION
from buildctl.supervisor.review_routing import changed_symbols, route_review
from tests import test_generated_review as fixture


class SpecialistReviewRoutingTests(unittest.TestCase):
    def setUp(self):
        self.phase_run = fixture.GeneratedReviewTests()
        self.addCleanup(self.phase_run.doCleanups)
        self.phase_run.setUp()
        self.roster = {
            "python": {"paths": ["**/*.py", "*.py"]},
            "generators": {"paths": ["generate.py"]},
            "unused": {"paths": ["*"]},
        }
        self.phase_run.config["specialists"] = self.roster

    def test_picked_globs_overlap_and_unmatched_files_go_to_generalist(self):
        self.assertEqual(
            route_review(["src/tools/make.py", "generate.py", "output.txt"],
                         ("python", "generators"), self.roster),
            {"src/tools/make.py": ["specialist:python"],
             "generate.py": ["specialist:python", "specialist:generators"],
             "output.txt": ["generalist"]},
        )

    def test_no_picks_routes_every_file_to_generalist(self):
        self.assertEqual(route_review(["generate.py", "output.txt"], (), self.roster),
                         {"generate.py": ["generalist"], "output.txt": ["generalist"]})

    def test_coverage_gap_stops_before_review(self):
        phase_run = self.phase_run
        with patch("buildctl.buildctl.route_review", return_value={"generate.py": ["generalist"]}):
            with self.assertRaisesRegex(HumanEscalation, "REVIEW_COVERAGE_GAP"):
                phase_run.run_phase(None)
        self.assertEqual(phase_run.review_calls, 0)
        self.assertEqual(phase_run.state.escalation_detail, "output.txt")

    def test_outline_includes_changed_and_removed_symbols(self):
        before = "class Builder:\n    def run(self):\n        return 1\n\ndef removed():\n    pass\n"
        after = "class Builder:\n    def run(self):\n        return 2\n\ndef added():\n    pass\n"
        self.assertEqual(changed_symbols("build.py", before, after),
                         ["Builder", "Builder.run", "added", "removed"])

    def test_outline_finds_a_script_function_with_a_body_edit(self):
        before = "export const run = () => {\n    return 1;\n};\n"
        after = before.replace("return 1", "return 2")
        self.assertEqual(changed_symbols("build.ts", before, after), ["run"])

    def test_coverage_and_receipt_record_routing_with_one_generalist_call(self):
        phase_run = self.phase_run
        phase_run.phase.specialists = ("python", "generators")
        (phase_run.workspace / "generate.py").write_text(phase_run.source + "def check():\n    pass\n")
        expected = {"generate.py": ["specialist:python", "specialist:generators"],
                    "output.txt": ["generalist"]}

        def review(phase, evidence, phase_result, output, timeout):
            self.assertEqual(evidence["review_routing"], expected)
            self.assertEqual({item["path"]: item["planned_reviewers"] for item in evidence["coverage"]},
                             expected)
            self.assertEqual(evidence["review_outline"],
                             [{"path": "generate.py", "symbols": ["check", "data"]},
                              {"path": "output.txt", "symbols": []}])
            prompt = phase_run.reviewer.build_prompt(phase, evidence, phase_result)
            self.assertIn('label="review_outline"', prompt)
            coverage = [
                {"path": item["path"], "digest": item["digest"], "change_type": item["change_type"],
                 "disposition": item.get("disposition", "clear"), "finding_refs": [], "unreviewed": False}
                for item in evidence["coverage"]
            ]
            return {**{key: evidence[key] for key in ("governance_sha", "snapshot_digest", "base_sha", "phase",
                                                      "delta_id", "reviewer")},
                    "schema_version": 2, "protocol_version": REVIEW_PROTOCOL_VERSION, "attempt": 1,
                    "evidence_digest": evidence["digest"], "verdict": "PASS", "findings": [], "coverage": coverage}

        with self.assertRaises(fixture.ReachedCommit):
            phase_run.run_phase(review)
        self.assertEqual(phase_run.review_calls, 1)
        control = phase_run.supervisor.control_root
        artifact = control / "artifacts" / "phase-1" / "REVIEW_ROUTING-1-1.json"
        self.assertEqual(json.loads(artifact.read_text())["routing"], expected)
        manifest = build_manifest(control, phase_run.config, phase=1, code_commit="commit",
                                  tree_hash="tree", base_sha=phase_run.state.base_sha,
                                  governance_sha="gov", attempt=1, previous=None, flags=[], ledger=[])
        routing, = [entry for entry in manifest["artifacts"] if entry["kind"] == "review_routing"]
        self.assertEqual(routing["routing"], expected)
        self.assertEqual(routing["review"], 1)
