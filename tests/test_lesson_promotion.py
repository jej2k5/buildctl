import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import main
from buildctl.supervisor.git import GitManager
from buildctl.supervisor.history_fetch import HISTORY_REMOTE_PREFIX
from buildctl.supervisor.lesson_files import Evidence, new_lesson, read_lesson
from buildctl.supervisor.lesson_history import history_entries
from buildctl.supervisor.lesson_requests import LessonRequestStore
from buildctl.supervisor.project_history import HistoryRef, project_identity
from tests.helpers import git
from tests.test_lesson_repeats import entry


class LessonPromotionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root, self.peer, self.shared = [self.base / name for name in ("river", "lake", "shared")]
        for repo in (self.root, self.peer, self.shared):
            repo.mkdir()
            git(repo, "init", "-q", "--template=")
            git(repo, "config", "user.email", "operator@example.org")
            git(repo, "config", "user.name", "Operator")
            git(repo, "commit", "--allow-empty", "-qm", f"Initial {repo.name}")
        self.project, _ = project_identity(GitManager(self.root, {}))
        self.other, _ = project_identity(GitManager(self.peer, {}))
        self.head = git(self.shared, "rev-parse", "HEAD")
        self.registry = self.shared / "projects.json"
        self.record = {"id": self.other, "name": "lake", "label": "Lake", "fetch": str(self.peer)}
        self.registry.write_text(json.dumps([self.record]))
        self.control = self.base / "control"
        environment = patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(self.control),
                                              "BUILDCTL_LESSONS_CHECKOUT": str(self.shared),
                                              "BUILDCTL_SUBPROCESS_ROLE": ""})
        environment.start()
        self.addCleanup(environment.stop)

        self.local_machine = "a" * 32
        self.peer_machine = "b" * 32
        self.append(self.root, entry(2, project=self.project, machine=self.local_machine))
        self.append(self.peer, entry(2, project=self.other, machine=self.peer_machine))
        path = self.root / "lessons" / "L-12.md"
        path.parent.mkdir()
        self.evidence = Evidence(self.project, 2, "regression", f"{self.local_machine}/phase-2-attempt-1")
        path.write_bytes(new_lesson(path, id="L-12", title="Check boundaries", kind="lesson",
                                    status="active", decided="2025-01-02", check="Check the boundary.",
                                    languages=("python",), paths=("src/**",), roles=("reviewer",),
                                    body="Validate the boundary before use.\n", evidence=(self.evidence,)).raw)
        self.promoted = self.shared / "lessons" / "S-river-12.md"

    def append(self, repo, record):
        HistoryRef(repo, subprocess.run, record["machine_id"]).append(record, self.base / "scratch")

    def call(self, *args, status=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--repo", str(self.root), "lessons", *args])
        self.assertEqual(code, status, out.getvalue() + err.getvalue())
        return out.getvalue() + err.getvalue()

    def suggestions(self):
        return json.loads(self.call("suggestions", "--json"))["suggestions"]

    def decide(self, suggestion, answer, *, status=0, nonce=None):
        return self.call("suggestions", "decide", suggestion["id"], answer, "--nonce",
                         nonce or suggestion["nonce"], "--checkout", str(self.shared), status=status)

    def test_promote_uses_lesson_number_and_leaves_file_uncommitted(self):
        self.call("promote", "L-12")
        lesson = read_lesson(self.promoted)
        self.assertEqual(lesson.id, "S-river-12")
        self.assertEqual(lesson.evidence, (self.evidence,))
        self.assertEqual(lesson.paths, ("src/**",))
        self.assertEqual(git(self.shared, "rev-parse", "HEAD"), self.head)
        self.assertEqual(git(self.shared, "diff", "--cached", "--name-only"), "")
        self.assertIn("already exists", self.call("promote", "L-12", status=2))

    def test_suggestions_json_contains_two_projects_and_nonce(self):
        suggestion, = self.suggestions()
        self.assertRegex(suggestion["nonce"], r"^[a-f0-9]{64}$")
        self.assertEqual(suggestion["lesson_id"], "L-12")
        self.assertEqual({row["project"] for row in suggestion["evidence"]}, {self.project, self.other})
        self.assertEqual(suggestion, self.suggestions()[0])

    def test_decline_is_remembered_as_a_suggestion(self):
        suggestion, = self.suggestions()
        self.decide(suggestion, "decline")
        self.append(self.peer, entry(3, project=self.other, machine=self.peer_machine))
        self.assertEqual(self.suggestions(), [])
        store = LessonRequestStore(self.control)
        self.assertIn(suggestion["id"], store.read_declines("suggestion"))
        self.assertEqual(store.read_declines(), {})
        self.assertFalse(self.promoted.exists())

    def test_approve_promotes_with_both_projects_and_refuses_stale_nonce(self):
        suggestion, = self.suggestions()
        self.append(self.peer, entry(3, project=self.other, machine=self.peer_machine))
        self.assertIn("changed", self.decide(suggestion, "approve", status=2))
        self.assertFalse(self.promoted.exists())
        current, = self.suggestions()
        self.decide(current, "approve")
        self.assertEqual({item.project for item in read_lesson(self.promoted).evidence},
                         {self.project, self.other})
        self.assertEqual(self.suggestions(), [])
        self.assertIn("already decided", self.decide(current, "approve", status=2))

    def test_unsafe_path_in_fetched_entry_is_refused(self):
        unsafe = entry(3, project=self.other, machine=self.peer_machine)
        unsafe["findings"][0]["path"] = "../outside"
        self.append(self.peer, unsafe)
        response = json.loads(self.call("suggestions", "--json", status=2))
        self.assertIn("Unsafe path", response["reason"])

    def test_only_history_ref_is_fetched_into_bare_cache(self):
        git(self.peer, "tag", "release")
        seen = []

        def inspect(root, project, prefix):
            self.assertEqual(git(root, "rev-parse", "--is-bare-repository"), "true")
            self.assertTrue(root.is_relative_to(self.control))
            refs = git(root, "for-each-ref", "--format=%(refname)").splitlines()
            self.assertEqual(refs, [HISTORY_REMOTE_PREFIX + self.peer_machine])
            seen.append(root)
            return history_entries(root, project, prefix)

        def read(root, project, prefix):
            if prefix == HISTORY_REMOTE_PREFIX:
                return inspect(root, project, prefix)
            return history_entries(root, project, prefix)

        with patch("buildctl.supervisor.lesson_history.history_entries", side_effect=read):
            self.assertEqual(len(self.suggestions()), 1)
        self.assertEqual(len(seen), 1)

    def test_never_push_during_listing_or_promotion(self):
        before = git(self.peer, "show-ref")
        with patch("subprocess.run", wraps=subprocess.run) as runner:
            suggestion, = self.suggestions()
            self.decide(suggestion, "approve")
        for call in runner.call_args_list:
            self.assertNotIn("push", call.args[0])
            self.assertNotIn("checkout", call.args[0])
        self.assertEqual(git(self.peer, "show-ref"), before)

    def test_transport_is_refused_before_git_runs(self):
        bad = {**self.record, "fetch": "git://example.org/lake"}
        self.registry.write_text(json.dumps([self.record, {**bad, "id": "invalid", "name": "invalid"}]))
        with patch("subprocess.run") as runner:
            response = json.loads(self.call("suggestions", "--json", status=2))
            runner.assert_not_called()
        self.assertIn("safe local path", response["reason"])

    def test_agent_cannot_promote_or_decide(self):
        suggestion, = self.suggestions()
        with patch.dict(os.environ, {"BUILDCTL_SUBPROCESS_ROLE": "implementer"}):
            self.assertIn("Only an operator", self.call("promote", "L-12", status=2))
            self.assertIn("Only an operator", self.decide(suggestion, "decline", status=2))
        self.assertFalse(self.promoted.exists())
        self.assertEqual(self.suggestions(), [suggestion])
