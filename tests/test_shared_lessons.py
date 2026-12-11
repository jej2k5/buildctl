import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from buildctl.buildctl import main
from buildctl.supervisor.lesson_delivery import pinned_delivery
from buildctl.supervisor.lesson_files import new_lesson
from buildctl.supervisor.lesson_pin import lesson_change_marker
from buildctl.supervisor.shared_lesson_fetch import _tree_paths
from buildctl.supervisor.state import StateStore
from buildctl.supervisor.trust import TrustStore, sha256_bytes
from tests.helpers import git
from tests.test_kernel_trust import governed_repository


class SharedLessonTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.root, _ = governed_repository(base)
        self.control = base / "control"
        self.source = base / "shared-source"
        self.source.mkdir()
        git(self.source, "init", "-q")
        git(self.source, "config", "user.email", "x@y")
        git(self.source, "config", "user.name", "Operator")
        self.lesson(self.source, "S-team-1")
        (self.source / "projects.json").write_text("[]\n")
        self.commit = self.save(self.source)
        self.configure()
        (self.root / "src").mkdir()
        (self.root / "src/main.py").write_text("pass\n")
        self.target = self.root / "lessons/shared"
        self.trust = TrustStore(self.root, self.control)
        self.phase = SimpleNamespace(allowed_paths=("src/main.py",))
        environment = patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(self.control), "BUILDCTL_SUBPROCESS_ROLE": ""})
        environment.start()
        self.addCleanup(environment.stop)

    def configure(self, **changes):
        path = self.root / "build.yaml"
        config = json.loads(path.read_text())
        config["lessons"] = {"shared": {"source": "../shared-source", "commit": self.commit, **changes}}
        path.write_text(json.dumps(config))

    def lesson(self, root, id, *, language="python", scope="src/", status="active",
               title=None, check=None):
        path = root / "lessons" / f"{id}.md"
        path.parent.mkdir(exist_ok=True)
        lesson = new_lesson(path, id=id, title=title or f"Title {id}", kind="practice",
                            status=status, decided="2026-12-01", check=check or f"Check {id}.",
                            languages=(language,), paths=(scope,), roles=("reviewer",),
                            body="Read the changed files.", decided_by="Operator")
        path.write_bytes(lesson.raw)
        return path

    def save(self, root):
        git(root, "add", "-A")
        git(root, "commit", "-qm", "Operator update")
        return git(root, "rev-parse", "HEAD")

    def call(self, *args, result=0):
        out, error = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(error):
            code = main(["--repo", str(self.root), *args])
        self.assertEqual(code, result, out.getvalue() + error.getvalue())
        return out.getvalue() + error.getvalue()

    def pin(self, sha):
        self.call("trust", "init", "--to", sha, "--confirm", sha)

    def delivery(self):
        return pinned_delivery(self.trust.snapshot, self.trust.config(), "reviewer", self.phase)

    def test_sync_copies_matching_active_lessons_at_pin_without_committing(self):
        self.lesson(self.source, "S-team-2", status="retired")
        self.lesson(self.source, "S-team-3", language="rust")
        self.lesson(self.source, "S-team-4", scope="other/")
        self.commit = self.save(self.source)
        self.configure()
        self.lesson(self.source, "S-team-5")
        self.save(self.source)
        before = git(self.root, "rev-parse", "HEAD")
        self.call("lessons", "sync")
        self.assertEqual({file.name for file in self.target.iterdir()}, {"S-team-1.md", "source.json"})
        self.assertEqual(json.loads((self.target / "source.json").read_text()),
                         {"commit": self.commit, "source": "../shared-source"})
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), before)
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only"), "")
        marker = lesson_change_marker(self.control)
        self.call("lessons", "sync")
        self.assertEqual(lesson_change_marker(self.control), marker)

    def test_bad_commit_or_unknown_key_is_refused(self):
        for changes, message in (({"commit": "short"}, "full 40-character"),
                                 ({"commit": "0" * 40}, "Could not fetch"),
                                 ({"extra": True}, "only source and commit")):
            with self.subTest(changes=changes):
                self.configure(**changes)
                self.assertIn(message, self.call("lessons", "sync", result=2))
                self.assertFalse(self.target.exists())

    def test_refuses_while_running_with_or_without_a_lock_owner(self):
        store = StateStore(self.control)
        with store.lock():
            self.assertIn("supervisor is busy", self.call("lessons", "sync", result=2))
        state = store.load()
        state.status = "running"
        store.save(state)
        with patch("buildctl.supervisor.shared_lessons.fetch_shared_lessons") as fetch:
            self.assertIn("last build stopped", self.call("lessons", "sync", result=2))
            fetch.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_only_the_operator_can_sync(self):
        with patch.dict(os.environ, {"BUILDCTL_SUBPROCESS_ROLE": "implementer"}):
            self.assertIn("Only an operator can change lessons", self.call("lessons", "sync", result=2))
        self.assertFalse(self.target.exists())

    def test_symlink_in_shared_commit_is_refused(self):
        (self.source / "lessons/S-team-2.md").symlink_to("S-team-1.md")
        self.commit = self.save(self.source)
        self.configure()
        self.assertIn("regular file", self.call("lessons", "sync", result=2))
        self.assertFalse(self.target.exists())

    def test_dotdot_and_absolute_tree_paths_are_refused(self):
        for name in (b"lessons/../S-team-1.md", b"/lessons/S-team-1.md"):
            with self.subTest(name=name), patch("buildctl.supervisor.shared_lesson_fetch._git",
                                              return_value=b"100644 blob object\t" + name + b"\0"):
                with self.assertRaisesRegex(ValueError, "Unsafe path"):
                    _tree_paths(self.source, self.commit)

    def test_dotdot_in_a_shared_filename_is_refused(self):
        path = self.source / "lessons/S-team-1.md"
        path.rename(path.with_name("S-team-..-1.md"))
        self.commit = self.save(self.source)
        self.configure()
        self.assertIn("outside the lesson layout", self.call("lessons", "sync", result=2))
        self.assertFalse(self.target.exists())

    def test_file_outside_layout_is_refused_without_replacing_copy(self):
        self.call("lessons", "sync")
        before = (self.target / "source.json").read_bytes()
        (self.source / "unexpected.md").write_text("Outside the layout.\n")
        self.commit = self.save(self.source)
        self.configure()
        self.assertIn("outside the lesson layout", self.call("lessons", "sync", result=2))
        self.assertEqual((self.target / "source.json").read_bytes(), before)

    def test_trust_init_fingerprints_shared_lessons_and_the_source_record(self):
        self.call("lessons", "sync")
        self.pin(self.save(self.root))
        manifest = self.trust.load()["manifest"]
        for path in self.target.iterdir():
            self.assertEqual(manifest[path.relative_to(self.root).as_posix()], sha256_bytes(path.read_bytes()))
        self.assertEqual(self.delivery().delivered, ("S-team-1",))

    def test_off_pin_copy_is_reported_and_not_delivered(self):
        self.call("lessons", "sync")
        self.lesson(self.source, "S-team-2")
        self.commit = self.save(self.source)
        self.configure()
        self.assertIn("off its pin", self.call("lessons", "status"))
        self.pin(self.save(self.root))
        self.assertEqual(self.delivery().receipt(), {"delivered": [], "omitted": [], "shared_copy": "off_pin"})

    def test_status_reports_missing_in_step_and_behind(self):
        self.assertIn("copy is missing", self.call("lessons", "status"))
        self.call("lessons", "sync")
        status = self.call("lessons", "status")
        self.assertIn("copy matches the pin", status)
        self.assertIn("in step", status)
        self.lesson(self.source, "S-team-2")
        head = self.save(self.source)
        status = self.call("lessons", "status")
        self.assertIn("behind the source", status)
        self.assertIn(head, status)
        self.assertIn("copy matches the pin", status)

    def test_project_lesson_wins_by_title_or_normalized_check(self):
        self.lesson(self.source, "S-team-2", title="Source title", check="Read the patch!")
        self.commit = self.save(self.source)
        self.configure()
        self.lesson(self.root, "L-1", title="Title S-team-1")
        self.lesson(self.root, "L-2", check="read the PATCH.")
        self.call("lessons", "sync")
        self.pin(self.save(self.root))
        self.assertEqual(self.delivery().receipt(), {
            "delivered": ["L-1", "L-2"], "omitted": [],
            "superseded": {"S-team-1": "L-1", "S-team-2": "L-2"},
        })

    def test_transport_addresses_are_refused_before_any_git_fetch(self):
        for address in ("ext::bad", "-bad"):
            with self.subTest(address=address), patch("buildctl.supervisor.shared_lesson_fetch._git") as git_run:
                self.configure(source=address)
                self.assertIn("must use HTTPS, SSH or a local path", self.call("lessons", "sync", result=2))
                git_run.assert_not_called()

    def test_widening_field_in_retired_shared_lesson_is_refused(self):
        path = self.lesson(self.source, "S-team-2", status="retired")
        path.write_text(path.read_text().replace("applies_to:", "allowed_paths: [any]\napplies_to:"))
        self.commit = self.save(self.source)
        self.configure()
        self.assertIn("unknown field allowed_paths", self.call("lessons", "sync", result=2))
        self.assertFalse(self.target.exists())

    def test_resume_requires_new_pin_after_sync_at_checkpoint(self):
        self.pin(self.save(self.root))
        with patch("buildctl.buildctl.require_fresh_conformance"):
            self.assertIn("CHECKPOINT_REQUIRED", self.call("run", result=2))
            self.call("lessons", "sync")
            self.assertIn("Lessons changed, so commit them and pin the new commit with buildctl trust init.",
                          self.call("resume", result=2))
            self.assertIn("Approve the updated checkpoint", self.call(
                "trust", "init", "--to", (head := self.save(self.root)), "--confirm", head))
        self.assertEqual(self.trust.load()["lesson_change_marker"], lesson_change_marker(self.control))
