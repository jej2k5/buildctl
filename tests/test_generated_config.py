import json
import tempfile
import unittest
from pathlib import Path

from buildctl.supervisor.git import GitManager, GitSafetyError
from buildctl.supervisor.phases import ConfigurationError, load_config_text
from buildctl.supervisor.trust import TrustStore
from tests.helpers import git
from tests.test_kernel_trust import CONFIG, governed_repository


def output(path="out/manual.html"):
    return {"path": path, "command": ["{python}", "docs/build.py"]}


class GeneratedConfigTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.repo, self.sha = governed_repository(self.base)
        self.store = TrustStore(self.repo, self.base / "control")

    def load(self, **config):
        return load_config_text(json.dumps({**CONFIG, **config}), self.repo)["generated"]

    def test_omitted_empty_and_valid_lists(self):
        self.assertEqual(self.load(), [])
        self.assertEqual(self.load(generated=[]), [])
        entries = [output(), {"path": "data.json", "command": ["python3", "data.py", ""]}]
        self.assertEqual(self.load(generated=entries), entries)
        (self.repo / "build.yaml").write_text(json.dumps({**CONFIG, "generated": entries}))
        git(self.repo, "add", "build.yaml")
        git(self.repo, "commit", "-qm", "declare outputs")
        sha = git(self.repo, "rev-parse", "HEAD")
        self.store.initialize(sha, sha)
        self.assertEqual(self.store.config()["generated"], entries)

    def test_invalid_list_or_entry(self):
        for value in (None, {}, "output"):
            with self.subTest(value=value), self.assertRaisesRegex(ConfigurationError, "generated must be a list"):
                self.load(generated=value)
        for entry in (None, {}, {"path": "out.txt"}, {"command": ["true"]}):
            with self.subTest(entry=entry), self.assertRaisesRegex(ConfigurationError, "path and a command"):
                self.load(generated=[entry])

    def test_invalid_paths(self):
        for path in (None, "", "/out.txt", "../out.txt", "out/../out.txt", "out/*.html",
                     "out/?.html", "out/[ab].html", "out/", "./out.txt", "out//page.html",
                     "C:/out.txt", r"out\page.html", "out\0page.html"):
            with self.subTest(path=path), self.assertRaisesRegex(ConfigurationError, "plain relative file path"):
                self.load(generated=[output(path)])

    def test_directory_and_symlink_escape(self):
        (self.repo / "out").mkdir()
        with self.assertRaisesRegex(ConfigurationError, "must name a file"):
            self.load(generated=[output("out")])
        (self.repo / "link").symlink_to(self.base, target_is_directory=True)
        for path in ("link", "link/file.txt"):
            with self.subTest(path=path), self.assertRaisesRegex(ConfigurationError, "inside the repository"):
                self.load(generated=[output(path)])

    def test_trust_init_refuses_a_directory_in_the_pinned_commit(self):
        (self.repo / "out").mkdir()
        (self.repo / "out/file.txt").write_text("output")
        config = {**CONFIG, "generated": [output("out")]}
        (self.repo / "build.yaml").write_text(json.dumps(config))
        git(self.repo, "add", "build.yaml", "out")
        git(self.repo, "commit", "-qm", "declare a directory")
        sha = git(self.repo, "rev-parse", "HEAD")
        with self.assertRaisesRegex(ConfigurationError, "must name a file"):
            self.store.initialize(sha, sha)

    def test_pinned_paths(self):
        (self.repo / "policy.md").write_text("policy")
        skill = self.repo / "kit/sample"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: sample\ndescription: A sample skill\n---\n")
        for path in ("build.yaml", "AGENTS.md", "CLAUDE.md", "prompts/new.md",
                     "templates/new.json", "policy.md", "kit/sample", "kit/sample/new.txt"):
            with self.subTest(path=path), self.assertRaisesRegex(ConfigurationError, "pinned by trust init"):
                self.load(generated=[output(path)], governance_documents=["policy.md"],
                          skills={"sample": {"path": "kit/sample"}})

    def test_duplicate_paths(self):
        with self.assertRaisesRegex(ConfigurationError, "listed twice"):
            self.load(generated=[output(), output()])

    def test_invalid_commands(self):
        for command in (None, "python3", [], [1], ["true", 1], ["", "docs/build.py"], ["true", "\0"]):
            with self.subTest(command=command), self.assertRaisesRegex(ConfigurationError, "list of strings"):
                self.load(generated=[{**output(), "command": command}])

    def test_phase_cannot_add_a_generated_entry(self):
        self.store.initialize(self.sha, self.sha)
        manager = GitManager(self.repo, self.store.config())
        workspace = manager.create_isolated_clone(self.sha, self.base / "phase")
        before = manager.manifest(workspace)
        (workspace / "build.yaml").write_text(json.dumps({**CONFIG, "generated": [output()]}))
        with self.assertRaisesRegex(GitSafetyError, "agent modified governance path: build.yaml"):
            manager.attributed_delta(workspace, before, ("build.yaml",))
        self.assertEqual(self.store.config()["generated"], [])
