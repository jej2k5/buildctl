import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation, main
from buildctl.supervisor.budget import BudgetLedger
from buildctl.supervisor.git import GitManager
from buildctl.supervisor.lesson_pending import PendingLessons
from buildctl.supervisor.state import StateStore
from buildctl.supervisor.trust import TrustStore
from tests.helpers import git
from tests.test_kernel_trust import governed_repository


class LessonResumeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.repo, _ = governed_repository(root)
        self.control = root / "control"
        self.store = StateStore(self.control)
        self.trust = TrustStore(self.repo, self.control)
        path = self.repo / "build.yaml"
        config = json.loads(path.read_text())
        config["phases"].append(dict(config["phases"][0], number=1, name="Next"))
        config["checkpoints"] = {"before_phases": [1], "mvp_completion": 1}
        config["governance_documents"] = ["PRODUCT.md"]
        path.write_text(json.dumps(config))
        (self.repo / "PRODUCT.md").write_text("Original product plan.\n")
        self.original = self.commit("build.yaml", "PRODUCT.md")
        for mock in (
            patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(self.control), "BUILDCTL_SUBPROCESS_ROLE": ""}),
            patch("buildctl.buildctl.require_fresh_conformance"),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        self.assertEqual(self.pin(self.original), (0, ""))
        state = self.store.load()
        state.completed_phases = [0]
        state.phase_attempts = {"0": 2}
        self.store.save(state)

    def call(self, *args):
        errors = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(errors):
            code = main(["--repo", str(self.repo), *args])
        return code, errors.getvalue().strip()

    def commit(self, *paths):
        git(self.repo, "add", *paths)
        git(self.repo, "commit", "-qm", "Operator update")
        return git(self.repo, "rev-parse", "HEAD")

    def pin(self, sha):
        return self.call("trust", "init", "--to", sha, "--confirm", sha)

    def checkpoint(self):
        code, detail = self.call("run")
        self.assertEqual((code, detail), (2, "buildctl: CHECKPOINT_REQUIRED"))
        return self.store.load()

    def queue_practice(self):
        body = self.control.parent / "practice.md"
        body.write_text("Use the project commit format.\n")
        self.assertEqual(self.call(
            "lessons", "practice", "new", "--title", "Commit format", "--check", "Read the commit title.",
            "--body", str(body), "--paths", "any", "--languages", "any", "--roles", "reviewer",
        ), (0, ""))

    def apply(self):
        self.queue_practice()
        self.assertEqual(self.call("lessons", "apply"), (0, ""))

    def assert_pin_required(self, command):
        self.assertEqual(self.call(command), (
            2, "buildctl: Lessons changed, so commit them and pin the new commit with buildctl trust init.",
        ))

    def test_resume_refused_after_apply(self):
        before = self.checkpoint()
        self.apply()
        self.assert_pin_required("resume")
        self.assert_pin_required("run")
        self.assertEqual(self.store.load(), before)

    def test_resume_after_pin_continues_the_checkpoint_attempt(self):
        before = self.checkpoint()
        self.apply()
        head = self.commit("lessons")
        self.assertEqual(self.pin(head), (0, "Approve the updated checkpoint for phase 1 to continue."))
        after = self.store.load()
        self.assertNotEqual(after.pending_approval.nonce, before.pending_approval.nonce)
        self.assertEqual(self.call("approve", "--nonce", before.pending_approval.nonce)[0], 2)
        self.assertEqual(self.call("approve", "--nonce", after.pending_approval.nonce), (0, ""))
        with patch.object(GitManager, "create_isolated_clone", side_effect=HumanEscalation("Clone reached")) as clone:
            self.assertEqual(self.call("run"), (2, "buildctl: Clone reached"))
        self.assertEqual(clone.call_args.args[0], head)
        self.assertEqual(self.store.load().phase_attempts, before.phase_attempts)

    def test_keeps_progress_attempts_and_spending_at_checkpoint(self):
        before = self.checkpoint()
        budget = BudgetLedger(self.control, 1)
        budget.reserve("implementation", 0, "previous-phase", 0.25)
        self.apply()
        head = self.commit("lessons")
        self.assertEqual(self.pin(head)[0], 0)
        after = self.store.load()
        self.assertEqual(after.completed_phases, before.completed_phases)
        self.assertEqual(after.current_phase, before.current_phase)
        self.assertEqual(after.phase_attempts, before.phase_attempts)
        self.assertEqual(after.governance_sha, head)
        self.assertEqual(budget.spent_today(), 0.25)

    def test_resume_without_lesson_change(self):
        self.assertEqual(self.call("pause"), (0, ""))
        self.assertEqual(self.call("resume"), (0, ""))
        self.assertEqual(self.store.load().status, "idle")

    def test_guard_clears_after_pinning_the_committed_lessons(self):
        self.apply()
        self.assertEqual(self.pin(self.original), (0, ""))
        self.assert_pin_required("run")
        self.assertEqual(self.call("pause"), (0, ""))
        self.assert_pin_required("resume")
        head = self.commit("lessons")
        self.assert_pin_required("resume")
        self.assertEqual(self.pin(head), (0, ""))
        self.assertEqual(self.call("resume"), (0, ""))
        self.assertEqual(self.trust.load()["governance_sha"], head)

    def test_other_governed_change_keeps_existing_checkpoint_behavior(self):
        before = self.checkpoint()
        self.apply()
        (self.repo / "PRODUCT.md").write_text("Revised product plan.\n")
        head = self.commit("lessons", "PRODUCT.md")
        code, detail = self.pin(head)
        self.assertEqual(code, 0)
        self.assertIn("run `buildctl retry`", detail)
        self.assertEqual(self.store.load(), before)
        self.assertEqual(self.trust.load()["governance_sha"], head)
        self.assertEqual(self.call("retry"), (0, ""))
        self.assertEqual(self.store.load().governance_sha, head)

    def test_retry_after_publishing_a_lesson_keeps_its_pin(self):
        self.queue_practice()
        pending = PendingLessons(self.control)
        write_record = pending.store.write_record

        def interrupt_after_publish(filename, journal):
            if "text" not in journal["entries"]["L-1"]:
                raise OSError("Interrupted while recording apply.")
            write_record(filename, journal)

        with patch.object(type(pending.store), "write_record", side_effect=interrupt_after_publish):
            self.assertEqual(self.call("lessons", "apply")[0], 2)
        head = self.commit("lessons")
        self.assertEqual(self.pin(head), (0, ""))
        self.assertEqual(self.call("lessons", "apply"), (0, ""))
        self.assertEqual(self.call("pause"), (0, ""))
        self.assertEqual(self.call("resume"), (0, ""))
