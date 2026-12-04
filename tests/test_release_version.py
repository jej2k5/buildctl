import re
import tomllib
import unittest
from pathlib import Path

from buildctl import __version__


ROOT = Path(__file__).resolve().parents[1]


class ReleaseVersionTests(unittest.TestCase):
    def test_package_versions_match_newest_release(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        release = re.search(
            r"^## \[(\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}$", changelog, re.MULTILINE
        )
        self.assertIsNotNone(release)
        expected = release.group(1)
        self.assertEqual(__version__, expected)

        for package in ("ui", "drafts", "discover"):
            with self.subTest(package=package):
                with (ROOT / package / "pyproject.toml").open("rb") as config:
                    self.assertEqual(tomllib.load(config)["project"]["version"], expected)
