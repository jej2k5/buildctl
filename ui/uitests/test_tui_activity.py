"""Read phase activity in the terminal over the demo build."""
import asyncio
from datetime import datetime
import json
import os
import shutil
import signal
import unittest
from unittest import mock

from buildctl_ui.actions import Build
from buildctl_ui.demo import build_temporary
from buildctl_ui.words import ACTIVITY_WORDS


class Activity(unittest.TestCase):
    def setUp(self):
        try:
            from buildctl_ui.tui import BuildctlTUI
        except ImportError:
            self.skipTest("Textual isn't installed")
        self.app_type = BuildctlTUI

    def demo(self, scenario):
        repo, control = build_temporary(scenario)
        self.addCleanup(shutil.rmtree, repo.parent)
        if scenario == "running":
            pid = json.loads((control / "supervisor.lock").read_text())["pid"]
            self.addCleanup(os.kill, pid, signal.SIGKILL)
        return Build.open(repo, control, demo=scenario)

    async def select_phase(self, app, pilot, phase):
        for _ in range(60):
            await pilot.pause(0.05)
            if app.model:
                break
        self.assertIsNotNone(app.model)
        await pilot.press("4")
        phases = app.query_one("#phases")
        phases.focus()
        index = next(i for i, item in enumerate(app.model["phases"]) if item["number"] == phase)
        distance = index - phases.cursor_row
        await pilot.press(*(["down" if distance > 0 else "up"] * abs(distance)))
        self.assertEqual(phases.cursor_row, index)

    def test_activity_and_record_at_80_columns(self):
        from rich.cells import cell_len
        from textual.containers import VerticalScroll
        from buildctl_ui.tui import ACTIVITY_WIDTHS, ActivityRecord

        build = self.demo("running")
        path = build.control_root / "artifacts/phase-12/EVIDENCE_FLAGS.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"flags": [{"flag": "changed_unreported", "path": "delivery.py"}]}))
        expected = list(reversed(build.activity(12)["rows"]))
        self.assertTrue(expected)

        async def drive():
            app = self.app_type(build)
            async with app.run_test(size=(80, 30)) as pilot:
                await self.select_phase(app, pilot, 12)
                table = app.query_one("#activity-table")
                self.assertIn("Changed, and the agent never mentioned it",
                              str(app.query_one("#activity-flags").render()))
                self.assertEqual(table.row_count, len(expected))
                self.assertEqual(table.scrollable_content_region.width, table.size.width)
                self.assertLessEqual(table.virtual_size.width, table.size.width)
                self.assertFalse(table.show_horizontal_scrollbar)
                for index, row in enumerate(expected):
                    cells = table.get_row_at(index)
                    at = datetime.fromisoformat(row["at"]).astimezone().strftime("%H:%M:%S")
                    self.assertEqual(cells[0].plain, at)
                    self.assertEqual(cells[1].plain, row["role"])
                    self.assertEqual(cells[2].plain, ACTIVITY_WORDS["kind_words"][row["kind"]])
                    target = cells[3].plain
                    self.assertTrue(row["target"].startswith(target.removesuffix("…")))
                    self.assertEqual(target.endswith("…"), cell_len(row["target"]) > ACTIVITY_WIDTHS[3])
                    self.assertEqual(cells[4].plain, "" if row["exit_code"] is None else str(row["exit_code"]))
                    self.assertEqual(cells[5].plain, ACTIVITY_WORDS["source_words"][row["source"]])
                    self.assertEqual(bool(cells[5].spans), row["source"] == "observed")
                    self.assertEqual(table.get_row_height(table.ordered_rows[index].key), 1)

                await pilot.press("tab")
                self.assertIs(app.focused, table)
                await pilot.press("enter")
                self.assertIsInstance(app.screen, ActivityRecord)
                scroll = app.screen.query_one(VerticalScroll)
                self.assertIs(app.focused, scroll)
                row = expected[0]
                records = build.record(12, row["record"], row["seq"])
                self.assertIn(records[0]["text"], str(app.screen.query_one("#record-text").render()))
                await pilot.press("escape")
                self.assertIs(app.focused, table)
                self.assertEqual(table.cursor_row, 0)

                await self.select_phase(app, pilot, 11)
                self.assertFalse(table.display)
                self.assertIn(ACTIVITY_WORDS["empty"], str(app.query_one("#activity-status").render()))

        asyncio.run(drive())

    def test_recording_off(self):
        build = self.demo("blocked")
        model = build.model()
        model["evidence"]["recording"] = False

        async def drive():
            app = self.app_type(build)
            async with app.run_test(size=(80, 30)) as pilot:
                await self.select_phase(app, pilot, 12)
                self.assertFalse(app.query_one("#activity-table").display)
                self.assertIn(ACTIVITY_WORDS["off"], str(app.query_one("#activity-status").render()))

        with mock.patch.object(build, "model", return_value=model), mock.patch.object(build, "activity") as activity:
            asyncio.run(drive())
            activity.assert_not_called()
