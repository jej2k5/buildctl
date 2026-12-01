"""The terminal UI's result toast: every lever outcome renders without crashing.

Textual's run_test turns notifications off by default, so a toast that can't render
passes every other test and only crashes for the operator. This test turns them on.

    PYTHONPATH=ui python3 -m unittest discover -s ui/uitests -t ui
"""
import asyncio
import time
import unittest
from unittest import mock

from buildctl_ui.actions import Build, Job, Refused
from buildctl_ui.demo import build_temporary


def outcome(kind):
    def pull(self, action, **kwargs):
        if kind == "refused":
            raise Refused("not available yet: [the sandbox] check")
        return Job(id="j", argv=["x"], pid=4242, log="", started_at=time.time(), detached=kind == "detached",
                   returncode=0 if kind == "ok" else 1, output="out [b]put[/b] with [brackets]\nsecond line")
    return pull


class Toast(unittest.TestCase):
    def test_every_lever_outcome_shows_a_toast(self):
        try:
            from buildctl_ui.tui import BuildctlTUI
        except ImportError:
            self.skipTest("Textual isn't installed")
        repo, control = build_temporary("fresh")
        build = Build.open(repo, control, demo="fresh")

        async def drive(kind):
            app = BuildctlTUI(build)
            async with app.run_test(size=(140, 50), notifications=True) as pilot:
                for _ in range(50):
                    await pilot.pause(0.05)
                    if app.model:
                        break
                lever = next(l for l in app.levers_by_number.values() if not l["confirm"])
                app.pull(lever, "")
                for _ in range(100):
                    await pilot.pause(0.02)
                    if app.screen.query("Toast"):
                        break
                self.assertTrue(app.screen.query("Toast"), f"no toast for a {kind} lever")
                app.screen._compositor.full_map  # the full layout renders every toast

        for kind in ("ok", "fail", "detached", "refused"):
            with self.subTest(kind=kind), mock.patch.object(Build, "pull", outcome(kind)):
                asyncio.run(drive(kind))


if __name__ == "__main__":
    unittest.main()
