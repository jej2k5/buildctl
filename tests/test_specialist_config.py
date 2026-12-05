import contextlib
import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import main
from buildctl.supervisor.phases import ConfigurationError, validate_config
from buildctl.supervisor.trust import TrustError, TrustStore
from tests.helpers import git
from tests.test_kernel_trust import CONFIG, governed_repository


class SpecialistConfigTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        self.repo, self.base_sha = governed_repository(base)
        self.control = base / "control"
        self.config = copy.deepcopy(CONFIG)
        self.brief = "prompts/specialists/frontend.md"
        self.brief_bytes = b"Review the console.\r\n"
        (self.repo / self.brief).parent.mkdir()
        (self.repo / self.brief).write_bytes(self.brief_bytes)
        self.entry = {
            "paths": ["ui/**", "docs/[0-9]*.md", "assets/"],
            "brief": self.brief,
            "skills": [],
            "reviewer_only": False,
            "reason": "The project has a console.",
        }
        self.pick = {"name": "frontend", "reason": "Adds a console panel."}
        self.config["specialists"] = {"frontend": self.entry}
        self.config["phases"][0]["specialists"] = [self.pick]
        self.config["operation_cost_usd"].update(review_specialist=2, review_combine=2, implement_brief=1)

    def assert_invalid(self, message):
        with self.assertRaisesRegex(ConfigurationError, message):
            validate_config(self.config, self.repo)

    def test_pick_must_name_a_roster_entry(self):
        self.pick["name"] = "backend"
        self.assert_invalid("phase 0 picks unknown specialist 'backend'")

    def test_pick_needs_a_reason(self):
        self.pick["reason"] = " "
        self.assert_invalid("phase 0 needs a non-empty reason")

    def test_default_and_configured_pick_limits(self):
        picks = [{"name": str(number), "reason": "Reviews the console."} for number in range(7)]
        self.config["specialists"] = {pick["name"]: self.entry for pick in picks}
        self.config["phases"][0]["specialists"] = picks
        self.assert_invalid("phase 0 picks 7 specialists but the limit is 6")
        self.config["limits"]["max_specialists_per_phase"] = 7
        validate_config(self.config, self.repo)
        self.config["limits"]["max_specialists_per_phase"] = 0
        self.assert_invalid("phase 0 picks 7 specialists but the limit is 0")

    def test_brief_must_stay_under_the_specialists_directory(self):
        for path in ("prompts/phases/p.md", "prompts/specialists/../phases/p.md"):
            with self.subTest(path=path):
                self.entry["brief"] = path
                self.assert_invalid("brief must be a file under prompts/specialists/")

    def test_brief_must_exist(self):
        (self.repo / self.brief).unlink()
        self.assert_invalid("brief file is missing")

    def test_rejects_bad_globs(self):
        for pattern in ("../ui/**", "/ui/**", "ui/[abc", ""):
            with self.subTest(pattern=pattern):
                self.entry["paths"] = [pattern]
                self.assert_invalid("bad paths glob")

    def test_skill_must_be_declared(self):
        self.entry["skills"] = ["unknown"]
        self.assert_invalid("unknown skill 'unknown'")

    def pin_specialists(self):
        (self.repo / "build.yaml").write_text(json.dumps(self.config))
        git(self.repo, "add", "build.yaml", self.brief)
        git(self.repo, "commit", "-qm", "Add specialists")
        sha = git(self.repo, "rev-parse", "HEAD")
        store = TrustStore(self.repo, self.control)
        return store, store.initialize(sha, sha)

    def test_pins_roster_and_exact_brief_bytes(self):
        store, anchor = self.pin_specialists()
        (self.repo / self.brief).write_text("Unpinned edit.\n")
        self.assertEqual(store.config()["specialists"], self.config["specialists"])
        self.assertEqual(anchor["manifest"][self.brief], hashlib.sha256(self.brief_bytes).hexdigest())
        self.assertEqual((store.snapshot / self.brief).read_bytes(), self.brief_bytes)

    def test_refuses_to_pin_a_brief_symlink(self):
        brief = self.repo / self.brief
        brief.unlink()
        brief.symlink_to("../phases/p.md")
        with self.assertRaisesRegex(ConfigurationError, "brief must be a regular file"):
            self.pin_specialists()

    def test_refuses_a_changed_pinned_brief(self):
        store, _ = self.pin_specialists()
        brief = store.snapshot / self.brief
        brief.chmod(0o600)
        brief.write_text("Changed brief.\n")
        with self.assertRaisesRegex(TrustError, "was changed after pinning"):
            store.config()

    def test_legacy_snapshot_digest(self):
        anchor = TrustStore(self.repo, self.control).initialize(self.base_sha, self.base_sha)
        legacy_files = {"build.yaml": json.dumps(CONFIG).encode(), "prompts/phases/p.md": b"p"}
        legacy_manifest = {path: hashlib.sha256(content).hexdigest() for path, content in legacy_files.items()}
        digest = hashlib.sha256(json.dumps(legacy_manifest, sort_keys=True).encode()).hexdigest()
        self.assertEqual(anchor["snapshot_digest"], digest)

    def test_cli_shows_pinned_picks_and_reasons(self):
        self.config["phases"].append({**CONFIG["phases"][0], "number": 1})
        self.pin_specialists()
        output = io.StringIO()
        with patch("buildctl.buildctl.control_root_for", return_value=self.control), contextlib.redirect_stdout(output):
            self.assertEqual(main(["--repo", str(self.repo), "inspect"]), 0)
        phases = json.loads(output.getvalue())["phases"]
        self.assertEqual(phases[0]["specialists"], [self.pick])
        self.assertEqual(phases[1]["specialists"], [])

        output = io.StringIO()
        with patch("buildctl.buildctl.control_root_for", return_value=self.control), contextlib.redirect_stdout(output):
            self.assertEqual(main(["--repo", str(self.repo), "validate"]), 0)
        self.assertIn("frontend (Adds a console panel.)", output.getvalue())
        self.assertIn("Phase 1 specialists (none)", output.getvalue())
