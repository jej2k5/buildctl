import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import main
from buildctl.supervisor.lesson_drafting import _lesson
from buildctl.supervisor.lesson_files import parse_lesson, read_lesson
from buildctl.supervisor.lesson_pending import PendingLessons
from buildctl.supervisor.lesson_repeats import repeat_groups
from buildctl.supervisor.state import StateStore
from tests.test_history_backfill import git
from tests.test_lesson_repeats import entry


class LessonApprovalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.repo = self.root / "project"
        self.control = self.root / "control"
        git(self.root, "init", str(self.repo))
        git(self.repo, "config", "user.name", "Example Operator")
        git(self.repo, "-c", "user.email=test@example.org", "commit", "--allow-empty", "-m", "Initial commit")
        self.head = git(self.repo, "rev-parse", "HEAD")
        env = patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(self.control), "BUILDCTL_SUBPROCESS_ROLE": ""})
        env.start()
        self.addCleanup(env.stop)
        self.pending = PendingLessons(self.control)
        self.requests = self.pending.store
        groups = repeat_groups("project", [entry(1, project="project"), entry(2, project="project")])
        self.key, request = next(iter(groups.items()))
        self.requests.add_requests(groups)
        self.draft = _lesson({"title": "Check boundaries", "check": "Check empty input.",
                              "body": "Reject empty input before processing it."}, request)
        self.requests.save_request(self.key, {"draft_status": "drafted", "draft": self.draft})
        self.nonce = self.call("drafts", "--json")[1]["drafts"][0]["nonce"]

    def call(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["--repo", str(self.repo), "lessons", *args])
        content = output.getvalue()
        return code, json.loads(content) if "--json" in args else content

    def decide(self, answer="approve", *args):
        return self.call("decide", self.key, answer, "--nonce", self.nonce, "--json", *args)

    def set_status(self, status, escalation_code=None):
        store = StateStore(self.control)
        state = store.load()
        state.status, state.escalation_code = status, escalation_code
        store.save(state)

    def assert_uncommitted(self):
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), self.head)
        self.assertEqual(git(self.repo, "diff", "--cached", "--name-only"), "")

    def test_approve_queues_valid_lesson(self):
        self.assertEqual(self.decide()[0], 0)
        row = self.call("pending", "--json")[1]["pending"][0]
        lesson = parse_lesson(Path("L-1.md"), row["text"].encode())
        self.assertEqual((lesson.id, lesson.title), ("L-1", "Check boundaries"))
        self.assertEqual(len(lesson.evidence), 2)
        self.assertFalse((self.repo / "lessons").exists())
        self.assertEqual(self.call("drafts", "--json")[1]["drafts"], [])

    def test_approve_edit(self):
        edit = self.root / "edit.md"
        edit.write_text(self.draft.replace("Check boundaries", "Check empty requests"))
        self.assertEqual(self.decide("approve", "--edit", str(edit), "--note", "Narrower title.")[0], 0)
        row = self.call("pending", "--json")[1]["pending"][0]
        self.assertIn("Check empty requests", row["text"])
        self.assertEqual(row["note"], "Narrower title.")

    def test_edit_with_widening_field_is_refused(self):
        edit = self.root / "edit.md"
        edit.write_text(self.draft.replace("---\n", "---\nallowed_paths: [any]\n", 1))
        code, result = self.decide("approve", "--edit", str(edit))
        self.assertEqual(code, 2)
        self.assertIn(f"{edit}:2: unknown field allowed_paths", result["reason"])
        self.assertEqual(self.call("pending", "--json")[1]["pending"], [])

    def test_decline_is_remembered(self):
        self.assertEqual(self.decide("decline", "--note", "Already covered.")[0], 0)
        self.assertEqual(self.requests.read_declines()[self.key]["reason"], "Already covered.")
        self.assertEqual(self.call("drafts", "--json")[1]["drafts"], [])

    def test_stale_nonce_refused_after_draft_changes(self):
        self.requests.save_request(self.key, {"draft": self.draft + "\nCheck whitespace too."})
        code, result = self.decide()
        self.assertEqual(code, 2)
        self.assertFalse(result["ok"])
        self.assertIn("changed", result["reason"])

    def test_apply_refuses_running_state_and_held_lock(self):
        self.assertEqual(self.decide()[0], 0)
        self.set_status("running")
        self.assertEqual(self.call("apply", "--json")[0], 2)
        self.assertFalse(self.call("pending", "--json")[1]["apply_allowed"])
        self.set_status("idle")
        with StateStore(self.control).lock():
            self.assertEqual(self.call("apply", "--json")[0], 2)
        self.assertFalse((self.repo / "lessons").exists())
        self.assertIsNone(self.pending.read()["changed_at"])

    def test_apply_while_idle_records_change_and_preserves_head(self):
        self.assertEqual(self.decide()[0], 0)
        self.assertEqual(self.call("apply", "--json")[1]["applied"], ["L-1"])
        self.assertEqual(read_lesson(self.repo / "lessons" / "L-1.md").title, "Check boundaries")
        marker = self.pending.read()["changed_at"]
        self.assertIsNotNone(marker)
        self.assertEqual(self.call("apply", "--json")[1]["applied"], [])
        self.assertEqual(self.pending.read()["changed_at"], marker)
        self.assert_uncommitted()

    def test_apply_at_checkpoint_leaves_checkpoint_state_and_head(self):
        self.set_status("human_escalation", "CHECKPOINT_REQUIRED")
        self.assertEqual(self.decide()[0], 0)
        before = StateStore(self.control).load()
        self.assertEqual(self.call("apply", "--json")[0], 0)
        self.assertEqual(StateStore(self.control).load(), before)
        self.assert_uncommitted()

    def test_apply_retries_after_file_was_published(self):
        self.assertEqual(self.decide()[0], 0)
        original_write = self.requests.write_record

        def interrupt(filename, record):
            if "text" not in record["entries"]["L-1"]:
                raise OSError("Interrupted while recording apply.")
            original_write(filename, record)

        with patch.object(type(self.requests), "write_record", side_effect=interrupt):
            self.assertEqual(self.call("apply", "--json")[0], 2)
        path = self.repo / "lessons" / "L-1.md"
        self.assertTrue(path.is_file())
        self.assertIsNotNone(self.pending.read()["changed_at"])
        before = path.stat().st_ino
        self.assertEqual(self.call("apply", "--json")[1]["applied"], ["L-1"])
        self.assertEqual(path.stat().st_ino, before)
        self.assertEqual(self.call("pending", "--json")[1]["pending"], [])

    def test_json_drafts_and_pending_report_apply_state(self):
        code, result = self.call("drafts", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(result["apply_allowed"])
        draft = result["drafts"][0]
        self.assertEqual(draft["nonce"], self.nonce)
        self.assertEqual([item["phase"] for item in draft["evidence"]], [1, 2])
        code, result = self.call("pending", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(result["pending"], [])
        self.assertTrue(result["apply_allowed"])
        self.assertIsNone(result["apply_reason"])

    def test_practice_records_git_user_and_supports_shared_checkout(self):
        body = self.root / "body.md"
        body.write_text("Use the project commit format.")
        args = ("practice", "new", "--title", "Commit format", "--check", "Read the commit title.",
                "--body", str(body), "--paths", "any", "--languages", "any", "--roles", "reviewer")
        self.assertEqual(self.call(*args)[0], 0)
        row = self.call("pending", "--json")[1]["pending"][0]
        lesson = parse_lesson(Path("L-1.md"), row["text"].encode())
        self.assertEqual((lesson.kind, lesson.decided_by), ("practice", "Example Operator"))
        self.assertFalse((self.repo / "lessons").exists())
        shared = self.root / "shared"
        git(self.root, "init", str(shared))
        self.assertEqual(self.call(*args, "--shared", "--checkout", str(shared))[0], 0)
        lesson = read_lesson(shared / "lessons" / "S-project-1.md")
        self.assertEqual(lesson.decided_by, "Example Operator")
        self.assertEqual(git(shared, "status", "--porcelain", "--untracked-files=all"),
                         "?? lessons/S-project-1.md")

    def test_agent_cannot_answer(self):
        with patch.dict(os.environ, {"BUILDCTL_SUBPROCESS_ROLE": "reviewer"}):
            code, result = self.decide()
        self.assertEqual(code, 2)
        self.assertIn("operator", result["reason"])
        self.assertEqual(self.call("pending", "--json")[1]["pending"], [])
