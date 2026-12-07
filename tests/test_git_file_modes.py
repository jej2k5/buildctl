import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from buildctl.supervisor.git import GitManager, GitSafetyError
from tests.helpers import git, repository


class GitFileModeTests(unittest.TestCase):
    def setUp(self):
        directory, self.root = repository()
        self.addCleanup(directory.cleanup)
        self.manager = GitManager(self.root, {})
        self.base = self.manager.current_sha()
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.workspace = self.manager.create_isolated_clone(self.base, Path(scratch.name) / "phase")
        self.baseline = self.manager.manifest(self.workspace)
        self.phase = SimpleNamespace(number=1, name="File modes")

    def delta(self, *allowed):
        return self.manager.attributed_delta(self.workspace, self.baseline, allowed, base_sha=self.base)

    def test_new_executable_and_regular_files_keep_their_git_modes(self):
        script = self.workspace / "deploy.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o700)
        (self.workspace / "plain.txt").write_text("plain\n")
        self.manager.apply_and_commit(self.workspace, self.delta("deploy.sh", "plain.txt"), self.phase, self.base)
        self.assertTrue(git(self.root, "ls-tree", "HEAD", "deploy.sh").startswith("100755 "))
        self.assertTrue(git(self.root, "ls-tree", "HEAD", "plain.txt").startswith("100644 "))

    def test_mode_only_change_is_reviewed_and_committed(self):
        git(self.root, "config", "core.filemode", "false")
        filename = "README.md"
        initial = self.delta(filename)
        (self.workspace / filename).chmod(0o755)
        delta = self.delta(filename)
        self.assertEqual(delta.added_or_modified, (filename,))
        self.assertNotEqual(delta.digest, initial.digest)
        change, = delta.changes
        self.assertEqual(change["digest"], change["previous_digest"])
        evidence = self.manager.review_evidence(self.workspace, delta, {"passed": True, "details": []})
        self.assertIn("mode 100644 → 100755", evidence["diff"])
        self.manager.apply_and_commit(self.workspace, delta, self.phase, self.base)
        self.assertTrue(git(self.root, "ls-tree", "HEAD", filename).startswith("100755 "))

    def test_mode_only_change_outside_allowed_paths_is_refused(self):
        (self.workspace / "README.md").chmod(0o755)
        with self.assertRaisesRegex(GitSafetyError, "unattributed path: README.md"):
            self.delta("deploy.sh")

    def test_commit_refuses_index_mode_that_differs_from_delta(self):
        (self.workspace / "README.md").chmod(0o755)
        (self.workspace / "README.md").write_text("changed\n")
        delta = self.delta("README.md")
        original = self.manager._git

        def stage_with_wrong_mode(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[0] == "add":
                original("update-index", "--chmod=-x", "README.md")
            return result

        with patch.object(self.manager, "_git", side_effect=stage_with_wrong_mode):
            with self.assertRaisesRegex(GitSafetyError, "staged mode differs"):
                self.manager.apply_and_commit(self.workspace, delta, self.phase, self.base)
        self.assertEqual(self.manager.current_sha(), self.base)

    def test_delta_refuses_baseline_with_wrong_mode(self):
        self.baseline["README.md"] = self.baseline["README.md"].replace("100644:", "100755:")
        (self.workspace / "README.md").write_text("changed\n")
        with self.assertRaisesRegex(GitSafetyError, "phase base mode differs"):
            self.delta("README.md")
