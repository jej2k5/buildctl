import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import main
from buildctl.supervisor.git import GitManager
from buildctl.supervisor.project_history import project_identity
from tests.helpers import git
from tests.test_kernel_trust import governed_repository


class LessonProjectTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root, _ = governed_repository(self.base)
        self.shared = self.base / "shared"
        self.shared.mkdir()
        git(self.shared, "init", "-q")
        git(self.shared, "config", "user.email", "x@y")
        git(self.shared, "config", "user.name", "Operator")
        self.registry = self.shared / "projects.json"
        self.registry.write_text("[]\n")
        git(self.shared, "add", "projects.json")
        git(self.shared, "commit", "-qm", "Shared lesson list")
        self.commit = git(self.shared, "rev-parse", "HEAD")
        self.configure(self.root)
        git(self.root, "remote", "add", "origin", "https://example.org/team/river.git")
        environment = patch.dict(os.environ, {"BUILDCTL_SUBPROCESS_ROLE": ""})
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("BUILDCTL_LESSONS_CHECKOUT", None)

    def configure(self, root, name="river"):
        path = root / "build.yaml"
        config = json.loads(path.read_text())
        config["lessons"] = {"name": name, "shared": {
            "source": os.path.relpath(self.shared, root), "commit": self.commit,
        }}
        path.write_text(json.dumps(config))

    def call(self, *args, root=None, result=0):
        out, error = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(error):
            code = main(["--repo", str(root or self.root), "lessons", "projects", *args])
        self.assertEqual(code, result, out.getvalue() + error.getvalue())
        return out.getvalue() + error.getvalue()

    def records(self):
        return json.loads(self.registry.read_text())

    def test_uncommitted_add_list_and_remove(self):
        self.call("add", "--label", "River service")
        identity, _ = project_identity(GitManager(self.root, {}))
        self.assertEqual(self.records(), [{
            "id": identity, "name": "river", "label": "River service",
            "fetch": "https://example.org/team/river.git",
        }])
        self.assertEqual(git(self.shared, "diff", "--name-only"), "projects.json")
        self.assertEqual(git(self.shared, "diff", "--cached", "--name-only"), "")
        before = self.registry.read_bytes()
        self.assertEqual(self.call("list"), "Projects that share lessons:\n  river  River service\n")
        self.assertEqual(self.registry.read_bytes(), before)
        self.call("remove", "river")
        self.assertEqual(self.records(), [])
        self.assertEqual(self.call("list"), "No projects share lessons yet.\n")
        self.assertEqual(git(self.shared, "rev-parse", "HEAD"), self.commit)
        self.assertEqual(git(self.shared, "diff", "--cached", "--name-only"), "")

    def test_credential_is_removed_from_fetch_and_identity(self):
        token = "ghp_" + "q" * 36
        git(self.root, "remote", "set-url", "origin",
            f"https://login:{token}@example.org/team/river.git?access={token}#fragment")
        self.assertNotIn(token, self.call("add"))
        self.assertNotIn(token, self.registry.read_text())
        self.assertEqual(self.records()[0]["id"], "example.org/team/river")
        self.assertEqual(self.records()[0]["fetch"], "https://example.org/team/river.git")

    def test_duplicate_project_is_refused(self):
        self.call("add")
        self.configure(self.root, "new-name")
        self.assertIn("already on the list", self.call("add", result=2))
        self.assertEqual(len(self.records()), 1)

    def test_duplicate_name_for_a_second_project_is_refused(self):
        self.call("add")
        parent = self.base / "second"
        parent.mkdir()
        other, _ = governed_repository(parent)
        self.configure(other)
        git(other, "remote", "add", "origin", "https://example.org/second/river.git")
        self.assertIn("duplicate project name river", self.call("add", root=other, result=2))
        self.assertEqual(len(self.records()), 1)

    def test_unsafe_local_fetch_is_refused(self):
        link = self.root / "linked"
        link.symlink_to(self.shared, target_is_directory=True)
        for address in ("../shared", str(link), "file:///tmp/%2e%2e/other"):
            with self.subTest(address=address):
                self.assertIn("local fetch path", self.call("add", "--fetch", address, result=2))
        self.assertEqual(self.records(), [])

    def test_transport_is_checked_before_writing(self):
        for address in ("ext" + "::anything", "git://example.org/river", "-invalid"):
            with self.subTest(address=address):
                self.assertIn("safe local path", self.call("add", f"--fetch={address}", result=2))
        self.assertEqual(self.records(), [])

    def test_ssh_fetch_keeps_login(self):
        address = "git@example.org:team/river.git"
        git(self.root, "remote", "set-url", "origin", address)
        self.call("add")
        self.assertEqual(self.records()[0]["fetch"], address)
        self.assertEqual(self.records()[0]["id"], "example.org/team/river")

    def test_checkout_flag_overrides_environment_and_source(self):
        other = self.base / "other"
        other.mkdir()
        git(other, "init", "-q")
        with patch.dict(os.environ, {"BUILDCTL_LESSONS_CHECKOUT": str(other)}):
            self.call("add", "--checkout", str(self.shared))
            self.assertEqual(self.call("list"), "No projects share lessons yet.\n")
            self.call("add")
        self.assertEqual(json.loads((other / "projects.json").read_text()), self.records())

    def test_operator_only_and_registry_symlink(self):
        with patch.dict(os.environ, {"BUILDCTL_SUBPROCESS_ROLE": "implementer"}):
            self.assertIn("Only an operator", self.call("add", result=2))
        target = self.base / "outside.json"
        target.write_text("[]\n")
        self.registry.unlink()
        self.registry.symlink_to(target)
        self.assertIn("regular file", self.call("add", result=2))
        self.assertEqual(target.read_text(), "[]\n")
