import re
import unittest
from pathlib import Path

from docs.build import render


ROOT = Path(__file__).resolve().parents[2]


class ReadmeTests(unittest.TestCase):
    def test_readme_links_every_chapter(self):
        sources = sorted((ROOT / "docs").glob("[0-9][0-9]*.md"))
        _, chapters, _ = render(sources)
        readme = (ROOT / "README.md").read_text()
        links = set(re.findall(r"\]\(https://jej2k5\.github\.io/buildctl/#([^\s)]+)\)", readme))
        missing = [f"{title} (#{chapter_id})" for chapter_id, title in chapters
                   if chapter_id not in links]
        self.assertEqual(missing, [], "Manual chapters missing README links")
