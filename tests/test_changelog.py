import re
import unittest
from datetime import date
from pathlib import Path


CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"
VERSION_HEADING = re.compile(r"## \[(\d+)\.(\d+)\.(\d+)\] - (\d{4}-\d{2}-\d{2})")
SECTION_HEADINGS = {
    "### Added",
    "### Changed",
    "### Deprecated",
    "### Removed",
    "### Fixed",
    "### Security",
}


class ChangelogTests(unittest.TestCase):
    def test_file_starts_with_changelog_heading(self):
        self.assertTrue(CHANGELOG.is_file())
        lines = CHANGELOG.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[:1], ["# Changelog"])

    def test_version_headings_are_dated_and_descending(self):
        lines = CHANGELOG.read_text(encoding="utf-8").splitlines()
        headings = [line for line in lines if line.startswith("## ")]
        self.assertEqual(headings[:1], ["## [Unreleased]"])
        self.assertGreater(len(headings), 1)

        versions = []
        for heading in headings[1:]:
            with self.subTest(heading=heading):
                match = VERSION_HEADING.fullmatch(heading)
                self.assertIsNotNone(match)
                major, minor, patch, released = match.groups()
                date.fromisoformat(released)
                versions.append((int(major), int(minor), int(patch)))

        self.assertEqual(versions, sorted(set(versions), reverse=True))

    def test_sections_use_keep_a_changelog_names(self):
        lines = CHANGELOG.read_text(encoding="utf-8").splitlines()
        for line in lines:
            if re.match(r"^#{3,}\s", line):
                with self.subTest(heading=line):
                    self.assertIn(line, SECTION_HEADINGS)

    def test_file_has_no_em_dash(self):
        self.assertNotIn("\N{EM DASH}", CHANGELOG.read_text(encoding="utf-8"))
