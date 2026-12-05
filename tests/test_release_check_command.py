"""Release-check outcomes and advisory approval at the MVP milestone."""
import io
import json
import os
import shutil
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import main
from buildctl.supervisor.state import ApprovalRequirement, BuildState
from tests.helpers import git
from tests.test_checkpoint_seams import Harness


class ReleaseCheckCommandTests(Harness):
    def setUp(self):
        super().setUp()
        fixture = Path(__file__).parent / "fixtures" / "target"
        shutil.copytree(fixture, self.repo, dirs_exist_ok=True)
        config_path = self.repo / "build.yaml"
        config = json.loads(config_path.read_text())
        for role in config["roles"].values():
            role["auth_mode"] = "none"
        config["git"]["integration_branch"] = "build/candidate"
        config_path.write_text(json.dumps(config))
        self.candidate = self.commit("build.yaml", config_path.read_text())
        git(self.repo, "branch", "build/candidate", self.candidate)
        self.other = self.commit("README.md", "Work for another branch.\n")
        self.report = self.store.directory / "release-check.json"

    def write_report(self, commit, status):
        self.report.write_text(json.dumps({
            "commit": commit, "status": status, "output_dir": "/tmp/check-output",
            "steps": [{"name": "install", "status": status}],
        }))

    def command(self, *options):
        out = io.StringIO()
        with patch.dict(os.environ, BUILDCTL_STATE_DIR=str(self.store.directory)), redirect_stdout(out):
            self.assertEqual(main(["--repo", str(self.repo), "release-check", *options]), 0)
        return out.getvalue().strip()

    def test_reports_all_outcomes_against_the_build_branch(self):
        self.assertEqual(self.command(), "No release check for this commit.")
        self.assertFalse(self.store.path.exists())
        self.write_report(self.candidate, "passed")
        self.assertEqual(self.command(), "Release check passed for this commit.")
        self.write_report(self.candidate, "failed")
        self.assertEqual(self.command(), "Release check failed at install.")
        self.write_report(self.other, "passed")
        self.assertEqual(self.command(), "Release check ran for a different commit.")
        for malformed in ("{", "{}", '{"commit": null}', "[]"):
            with self.subTest(malformed=malformed):
                self.report.write_text(malformed)
                result = json.loads(self.command("--json"))
                self.assertEqual(result["status"], "none")
                self.assertIn("saved result is invalid", result["message"])
        self.assertFalse(self.store.path.exists())

    def test_cautions_leave_mvp_approval_available(self):
        for status in ("none", "failed", "stale"):
            with self.subTest(status=status):
                if status != "none":
                    self.write_report(self.other if status == "stale" else self.candidate,
                                      "passed" if status == "stale" else "failed")
                state = self.store.load() if self.store.path.exists() else BuildState()
                state.status = "human_escalation"
                state.escalation_code = "CHECKPOINT_REQUIRED"
                state.phase_attempts["1"] = 1
                state.pending_approval = ApprovalRequirement(
                    "mvp_completion", 1, 1, self.supervisor.git.tree_hash(),
                    "governance", state.generation, "waiting-for-ok",
                )
                self.store.save(state)
                before = self.store.path.read_bytes()
                self.assertEqual(json.loads(self.command("--json"))["status"], status)
                self.assertEqual(self.store.path.read_bytes(), before)
                self.assertIsNone(self.approve().pending_approval)
