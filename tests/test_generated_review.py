import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation, Supervisor
from buildctl.supervisor.claude import ClaudeAdapter
from buildctl.supervisor.codex import CodexAdapter
from buildctl.supervisor.evidence import build_manifest
from buildctl.supervisor.git import GitManager
from buildctl.supervisor.isolation import FakeIsolationBackend
from buildctl.supervisor.review import REVIEW_PROTOCOL_VERSION
from buildctl.supervisor.state import BuildState, StateStore
from tests.helpers import repository


class ReachedCommit(RuntimeError):
    pass


class GeneratedReviewTests(unittest.TestCase):
    def setUp(self):
        directory, repo = repository()
        self.addCleanup(directory.cleanup)
        workspace = repo / "work"
        workspace.mkdir()
        shutil.copyfile(repo / "README.md", workspace / "README.md")
        control = repo / "control"
        control.mkdir()
        supervisor = Supervisor.__new__(Supervisor)
        self.supervisor = supervisor
        supervisor.root = supervisor.snapshot = repo
        supervisor.control_root = control
        supervisor.store = StateStore(control)
        supervisor.backend = FakeIsolationBackend()
        supervisor.runner = subprocess.run
        supervisor.evidence = None
        self.generator = [sys.executable, "generate.py"]
        self.config = {"generated": [{"path": "output.txt", "command": self.generator}],
                       "limits": {"max_consecutive_failures": 5, "max_phase_attempts": 3,
                                  "max_review_file_bytes": 1000, "max_semantic_review_attempts": 1,
                                  "max_debate_rounds": 1},
                       "roles": {"reviewer": {"protocol_version": REVIEW_PROTOCOL_VERSION,
                                              "context_documents": [], "vendor": "test",
                                              "model_family": "test", "prompt_lineage": "test"}}}
        supervisor.config = self.config
        supervisor.git = GitManager(repo, self.config)
        supervisor._checkpoint = lambda *_: None
        supervisor._advance_preconditions = lambda *_: (True, True)
        self.state = BuildState(current_phase=1, phase_attempts={"1": 1}, workspace=str(workspace),
                                base_sha=supervisor.git.current_sha(), governance_sha="gov",
                                snapshot_digest="snapshot",
                                deadline_at=(datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat())
        self.phase = SimpleNamespace(number=1, prompt=repo / "README.md", allowed_paths=("output.txt", "generate.py"),
                                     required_files=("output.txt",), commands=(), invariants=(),
                                     claude_review_required=True, max_remediation_attempts=0,
                                     debate_on_architecture_disagreement=False)
        self.workspace = workspace
        (control / "phase-1-baseline.json").write_text(json.dumps(supervisor.git.manifest(workspace)))
        self.payload = "x" * 3000
        self.source = ("from pathlib import Path\n"
                       "data = 'x' * 3000\n"
                       "Path('output.txt').write_text(data)\n"
                       "print(data)\n")
        (workspace / "output.txt").write_text(self.payload)
        (workspace / "generate.py").write_text(self.source)
        self.reviewer = ClaudeAdapter(SimpleNamespace(config=self.config), repo)

    def run_phase(self, review):
        def agent_operation(state, phase, kind, paid, output, run, **kwargs):
            if kind == "implement":
                return {"status": "complete"}
            return run(30)

        with patch.object(self.supervisor, "_agent_operation", side_effect=agent_operation), \
                patch.object(self.supervisor.git, "apply_and_commit", side_effect=ReachedCommit), \
                patch.object(ClaudeAdapter, "review", side_effect=review) as reviewer:
            try:
                self.supervisor._run_phase(self.state, self.phase)
            finally:
                self.review_calls = reviewer.call_count

    def test_large_match_advances_with_generated_coverage_and_receipt(self):
        def review(phase, evidence, phase_result, output, timeout):
            prompt = self.reviewer.build_prompt(phase, evidence, phase_result)
            self.assertIn("Rebuilt by the declared command and matched.", prompt)
            self.assertNotIn("x" * 100, prompt)
            files = {item["path"]: item for item in evidence["changed_files"]}
            self.assertEqual(files["generate.py"]["content"], self.source)
            item = files["output.txt"]
            self.assertIsNone(item["content"])
            self.assertEqual(item["digest"], item["agent_digest"])
            self.assertEqual(item["digest"], item["rebuilt_digest"])
            self.assertEqual(item["command"], self.generator)
            coverage = [{"path": entry["path"], "digest": entry["digest"], "change_type": entry["change_type"],
                         "disposition": entry.get("disposition", "clear"), "finding_refs": [], "unreviewed": False}
                        for entry in evidence["coverage"]]
            self.assertEqual(coverage[1]["disposition"], "rebuilt_and_matched")
            return {**{key: evidence[key] for key in ("governance_sha", "snapshot_digest", "base_sha", "phase",
                                                      "delta_id", "reviewer")},
                    "schema_version": 2, "protocol_version": REVIEW_PROTOCOL_VERSION, "attempt": 1,
                    "evidence_digest": evidence["digest"], "verdict": "PASS", "findings": [], "coverage": coverage}

        with self.assertRaises(ReachedCommit):
            self.run_phase(review)
        manifest = build_manifest(self.supervisor.control_root, self.config, phase=1, code_commit="commit",
                                  tree_hash="tree", base_sha=self.state.base_sha, governance_sha="gov",
                                  attempt=1, previous=None, flags=[], ledger=[])
        match, = manifest["artifacts"][0]["rebuilt_and_matched"]
        self.assertEqual(match["path"], "output.txt")
        self.assertEqual(match["command"], self.generator)
        self.assertEqual(match["agent_digest"], match["rebuilt_digest"])

    def test_mismatch_stops_before_review(self):
        (self.workspace / "output.txt").write_text("different output\n")
        with self.assertRaisesRegex(HumanEscalation, "GENERATED_FILE_MISMATCH"):
            self.run_phase(None)
        self.assertEqual(self.review_calls, 0)

    def test_large_undeclared_output_stops_before_review(self):
        self.config["generated"] = []
        with self.assertRaisesRegex(HumanEscalation, "UNREVIEWABLE_DELTA"):
            self.run_phase(None)
        self.assertEqual(self.review_calls, 0)

    def test_implementer_prompt_carries_limit(self):
        prompt = CodexAdapter(SimpleNamespace(config=self.config), self.supervisor.root).prompt(self.phase)
        self.assertIn("Keep each new hand-written file under `limits.max_review_file_bytes`.", prompt)
        self.assertIn("Split a module before it grows past the limit.", prompt)
