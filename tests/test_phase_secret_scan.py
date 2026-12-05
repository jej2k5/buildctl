import unittest
from pathlib import Path

from buildctl.supervisor.git import GitManager, GitSafetyError
from tests.helpers import git, repository


class PhaseSecretScanTests(unittest.TestCase):
    def setUp(self):
        temporary, root = repository()
        self.addCleanup(temporary.cleanup)
        self.manager = GitManager(root, {})
        self.path = "fixture.txt"
        self.original = "sk" + "-" + "A1b2C3d4" * 6 + "\nnote = placeholder\n"
        self.credential = "sk" + "-" + "Z9y8X7w6" * 6
        (root / self.path).write_text(self.original)
        git(root, "add", self.path)
        git(root, "commit", "-qm", "add fixture")
        self.base = self.manager.current_sha()
        self.workspace = self.manager.create_isolated_clone(self.base, Path(temporary.name) / "phase")
        self.baseline = self.manager.manifest(self.workspace)
        self.target = self.workspace / self.path

    def delta(self):
        return self.manager.attributed_delta(self.workspace, self.baseline, (self.path, "new.txt"),
                                             base_sha=self.base)

    def assert_scan_stops(self):
        with self.assertRaisesRegex(GitSafetyError, "secret-like content in phase path"):
            self.delta()

    def test_existing_secret_with_harmless_addition(self):
        self.target.write_text(self.original + "another note\n")
        self.assertEqual(self.delta().added_or_modified, (self.path,))

    def test_secret_on_added_line_even_if_staged(self):
        self.target.write_text(self.original + self.credential + "\n")
        git(self.workspace, "add", self.path)
        self.assert_scan_stops()

    def test_secret_spliced_into_existing_line(self):
        self.target.write_text(self.original.replace("placeholder", self.credential))
        self.assert_scan_stops()

    def test_secret_split_across_adjacent_added_lines(self):
        self.target.write_text(self.original + self.credential[:10] + "\n" + self.credential[10:] + "\n")
        self.assert_scan_stops()

    def test_secret_after_first_window_in_new_file(self):
        (self.workspace / "new.txt").write_text("x" * 14_980 + " " + self.credential + "\n")
        self.assert_scan_stops()

    def test_deleted_file_with_secret(self):
        self.target.unlink()
        self.assertEqual(self.delta().deleted, (self.path,))
