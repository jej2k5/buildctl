import re
import unittest

from tests.test_changelog import CHANGELOG


class ChangelogProvenanceTests(unittest.TestCase):
    def test_milestone_names_the_four_hand_commits(self):
        changelog = CHANGELOG.read_text(encoding="utf-8")
        sections = re.split(r"^## ", changelog, flags=re.MULTILINE)
        section = next(section for section in sections if section.startswith("[0.3.0] - "))
        for commit in ("eaac75d", "716d847", "78dbacb", "8f87946"):
            with self.subTest(commit=commit):
                self.assertIn(f"`{commit}`", section)

    def test_heading_links_have_definitions(self):
        changelog = CHANGELOG.read_text(encoding="utf-8")
        headings = re.findall(r"^#{1,6} .*$", changelog, re.MULTILINE)
        references = set(re.findall(r"\[([^\]]+)\]", "\n".join(headings)))
        definitions = set(re.findall(r"^\[([^\]]+)\]:[ \t]*\S+", changelog, re.MULTILINE))
        self.assertEqual(references - definitions, set())
