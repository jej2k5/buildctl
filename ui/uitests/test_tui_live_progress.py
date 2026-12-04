"""Watch live progress and activity in the terminal demo."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
import shutil
import signal
import unittest
from unittest import mock

from buildctl_ui.actions import Build
from buildctl_ui.demo import build_temporary
from buildctl_ui.words import HEARTBEAT_WORDS


class LiveTerminalProgress(unittest.TestCase):
    def setUp(self):
        try:
            from buildctl_ui import tui
        except ImportError:
            self.skipTest("Textual isn't installed")
        self.tui = tui
        repo, control = build_temporary("running")
        self.addCleanup(shutil.rmtree, repo.parent)
        pid = json.loads((control / "supervisor.lock").read_text())["pid"]
        self.addCleanup(os.kill, pid, signal.SIGKILL)
        self.build = Build.open(repo, control, demo="running")
        self.model = self.build.model()

    async def open_progress(self, app, pilot):
        for _ in range(60):
            if tracks := app.query("#progress-steps"):
                await pilot.press("2")
                return tracks.first()
            await pilot.pause(0.05)
        self.fail("The demo did not render its step track")

    def test_heartbeat_states_and_expiration(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        heartbeat = self.model["heartbeat"]
        heartbeat.update(status="working", at=now.isoformat(),
                         last_activity_at=(now - timedelta(minutes=6)).isoformat())
        hb_phase = heartbeat.copy()
        app = self.tui.BuildctlTUI(self.build)
        app.animation_level = "full"

        async def drive(clock):
            async with app.run_test(size=(100, 30)) as pilot:
                track = await self.open_progress(app, pilot)
                working = str(track.render())
                self.assertIn(HEARTBEAT_WORDS["working"], working)
                self.assertRegex(working, r"Phase 13 of \d+ · step \d+ of \d+ \(")
                self.assertIsNotNone(track.spinner_timer)
                frame = track.frame
                await pilot.pause(0.16)
                self.assertNotEqual(track.frame, frame)

                clock.now.return_value = now + timedelta(seconds=15)
                await pilot.pause(0.2)
                stale = str(track.render())
                self.assertIsNone(track.spinner_timer)
                self.assertIn(HEARTBEAT_WORDS["stopped_at"].format(time=now.astimezone().strftime("%H:%M")), stale)
                self.assertIn(HEARTBEAT_WORDS["status_hint"], stale)

                clock.now.return_value = now
                for status in ("quiet", "stopped_responding", "absent"):
                    with self.subTest(status=status):
                        self.model["heartbeat"] = ({"status": status} if status == "absent"
                                                   else dict(hb_phase, status=status))
                        await app.render_line(self.model)
                        await pilot.pause()
                        track = app.query_one("#progress-steps")
                        line = str(track.render())
                        if status == "quiet":
                            self.assertIn(HEARTBEAT_WORDS["quiet"].format(minutes=6), line)
                            self.assertIsNotNone(track.spinner_timer)
                        else:
                            self.assertIsNone(track.spinner_timer)
                        if status == "stopped_responding":
                            self.assertIn(HEARTBEAT_WORDS["status_hint"], line)
                        if status == "absent":
                            self.assertNotIn("elapsed", line)
                            self.assertNotIn(HEARTBEAT_WORDS["stopped_responding"], line)
                            self.assertNotIn(HEARTBEAT_WORDS["working"], line)

        with mock.patch.object(self.tui, "datetime", wraps=datetime) as clock, \
                mock.patch.object(self.build, "model", return_value=self.model):
            clock.now.return_value = now
            asyncio.run(drive(clock))

    def test_clocks_advance_with_animations_disabled(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        self.model["heartbeat"].update(status="working", at=now.isoformat(),
                                       step_started_at=(now - timedelta(seconds=10)).isoformat())
        self.model["current"]["deadline_at"] = (now + timedelta(
            minutes=self.model["config"]["limits"]["max_phase_minutes"], seconds=-30)).isoformat()

        async def drive(clock):
            app = self.tui.BuildctlTUI(self.build)
            async with app.run_test(size=(100, 30)) as pilot:
                track = await self.open_progress(app, pilot)
                self.assertIsNone(track.spinner_timer)
                self.assertIn("▬", str(track.render()))
                self.assertIn("Phase elapsed 0m 30s", str(track.render()))
                self.assertIn("Step elapsed 0m 10s", str(track.render()))
                clock.now.return_value = now + timedelta(seconds=1)
                await pilot.pause(1.1)
                self.assertIn("Phase elapsed 0m 31s", str(track.render()))
                self.assertIn("Step elapsed 0m 11s", str(track.render()))

        # Textual reads TEXTUAL_ANIMATIONS into a module constant at import time.
        with mock.patch("textual.constants.TEXTUAL_ANIMATIONS", "none"), \
                mock.patch.object(self.tui, "datetime", wraps=datetime) as clock, \
                mock.patch.object(self.build, "model", return_value=self.model):
            clock.now.return_value = now
            asyncio.run(drive(clock))

    def test_new_activity_row_highlights_once(self):
        feed = self.build.activity(12)
        row = dict(feed["rows"][-1], seq=10000)

        async def drive():
            app = self.tui.BuildctlTUI(self.build)
            async with app.run_test(size=(100, 30)) as pilot:
                await self.open_progress(app, pilot)
                await pilot.press("4")
                phases = app.query_one("#phases")
                phases.move_cursor(row=next(i for i, phase in enumerate(app.model["phases"]) if phase["number"] == 12))
                await pilot.pause()
                table = app.query_one("#activity-table")
                self.assertTrue(table.row_count)
                self.assertFalse(table.get_row_at(0)[0].spans)
                feed["rows"].append(row)
                app.refresh_phase_detail()
                self.assertEqual(str(table.get_row_at(0)[0].spans[0].style), "reverse")
                self.assertFalse(table.get_row_at(1)[0].spans)
                await pilot.pause(1.1)
                app.refresh_phase_detail()
                self.assertFalse(table.get_row_at(0)[0].spans)

        with mock.patch.object(self.build, "activity", return_value=feed):
            asyncio.run(drive())
