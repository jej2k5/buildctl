"""The terminal UI can decide a debate: it shows the findings and sends the operator's ruling.

    PYTHONPATH=ui python3 -m unittest discover -s ui/uitests -t ui
"""
import asyncio
import time
import unittest
from unittest import mock

from buildctl_ui.actions import Build, Job
from buildctl_ui.demo import build_temporary


class Decide(unittest.TestCase):
    def test_the_debate_stop_offers_decide_and_sends_the_ruling(self):
        try:
            from buildctl_ui.tui import BuildctlTUI, Decide as DecideScreen
            from textual.widgets import RadioButton, Static, TextArea
        except ImportError:
            self.skipTest("Textual isn't installed")
        repo, control = build_temporary("debate")
        build = Build.open(repo, control, demo="debate")
        sent = {}

        def pull(self, action, **kwargs):
            sent.update(action=action, **kwargs)
            return Job(id="j", argv=["debate"], pid=1, log="", started_at=time.time(), detached=False,
                       returncode=0, output="recorded")

        async def drive():
            app = BuildctlTUI(build)
            async with app.run_test(size=(140, 60), notifications=True) as pilot:
                for _ in range(60):
                    await pilot.pause(0.05)
                    if app.model:
                        break
                await pilot.press("3")
                await pilot.pause(0.3)
                stop = "\n".join(str(w.render()) for w in app.query_one("#stop-view").query(Static))
                self.assertIn("Debate", stop)
                self.assertIn("Decide under What you can do", stop)
                index, lever = next((i, l) for i, l in app.levers_by_number.items() if l["action"] == "decide")
                self.assertTrue(lever["enabled"])
                app.query_one(f"#lever-{index}").press()
                await pilot.pause(0.3)
                screen = app.screen
                self.assertIsInstance(screen, DecideScreen)
                sign = screen.query_one("#sign")
                self.assertTrue(sign.disabled)
                own = next(b for b in screen.query(RadioButton) if b.name == "own")
                own.value = True
                await pilot.pause(0.1)
                self.assertTrue(sign.disabled, "your own ruling needs text")
                screen.query_one("#text", TextArea).text = "Check every ancestor SKILL.md."
                await pilot.pause(0.1)
                self.assertFalse(sign.disabled)
                sign.press()
                for _ in range(100):
                    await pilot.pause(0.02)
                    if sent:
                        break

        with mock.patch.object(Build, "pull", pull):
            asyncio.run(drive())
        self.assertEqual(sent["action"], "decide")
        self.assertEqual(sent["answer"], "own")
        self.assertEqual(sent["text"], "Check every ancestor SKILL.md.")


if __name__ == "__main__":
    unittest.main()
