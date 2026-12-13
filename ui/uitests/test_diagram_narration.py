import hashlib
import runpy
import unittest
from pathlib import Path


DIAGRAMS = Path(__file__).resolve().parents[2] / "docs" / "diagrams"


class DiagramNarrationTests(unittest.TestCase):
    def test_diagram_narration_matches_captions(self):
        generator = runpy.run_path(str(DIAGRAMS / "diagrams.py"))
        speakable = generator["speakable"]
        for view, _, draw in generator["VIEWS"]:
            _, steps = draw()
            for index, step in enumerate(steps):
                with self.subTest(view=view, step=index + 1):
                    spoken = speakable(step["title"] + ". " + step["cap"])
                    digest = hashlib.sha1(spoken.encode("utf-8")).hexdigest()[:10]
                    clip = DIAGRAMS / "voice" / f"{view}-{index:02d}-{digest}.mp3"
                    self.assertTrue(clip.is_file(), f"Missing clip {clip.name}")
