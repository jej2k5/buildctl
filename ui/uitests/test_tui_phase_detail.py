"""Read the selected demo phase's detail with the same Build reads as the console."""
import asyncio
import json
import shutil
import unittest
from datetime import datetime

from buildctl.supervisor.review import NON_BLOCKING_FINDING_STATUSES, SEVERITY
from buildctl_ui.actions import Build
from buildctl_ui.demo import _review_artifacts, _running_record, build_temporary


class PhaseDetail(unittest.TestCase):
    def test_phase_detail_at_80_and_160_columns(self):
        try:
            from textual.containers import VerticalScroll
            from buildctl_ui.tui import ActivityRecord, BuildctlTUI, ReadOnlyPane
        except ImportError:
            self.skipTest("Textual isn't installed")

        repo, control = build_temporary("docs")
        self.addCleanup(shutil.rmtree, repo.parent)
        _review_artifacts(control, 12, 1)
        _running_record(control, "phase-12:implement:1")
        build = Build.open(repo, control, demo="docs")
        model = build.model()
        findings = [f for f in model["current"]["review"]["findings"]
                    if f["status"] not in NON_BLOCKING_FINDING_STATUSES]
        files = model["current"]["artifacts"]
        calls = next(p["operations"] for p in model["phases"] if p["number"] == 12)
        report = build.documentation(12)["results"][-1]
        activity = build.activity(12)["rows"][-1]
        record = build.record(12, activity["record"], activity["seq"])
        self.assertTrue(findings and files and calls and report and record)

        async def drive(width):
            app = BuildctlTUI(build)
            async with app.run_test(size=(width, 30)) as pilot:
                for _ in range(60):
                    if app.model:
                        break
                    await pilot.pause(0.05)
                self.assertIsNotNone(app.model)
                await pilot.press("4")
                phases = app.query_one("#phases")
                phases.focus()
                index = next(i for i, p in enumerate(model["phases"]) if p["number"] == 12)
                phases.move_cursor(row=index)
                await pilot.pause()

                def text(selector):
                    return str(app.query_one(selector).render())

                displayed = text("#phase-findings")
                offset = 0
                for finding in sorted(findings, key=lambda f: -SEVERITY[f["severity"]]):
                    row = f"{finding['severity']}  {finding['claim']}"
                    offset = displayed.index(row, offset) + len(row)
                    self.assertIn(f"{finding['path']}:{finding['line']}", displayed)
                doc_call = next(o for o in calls if o["kind"] == "document-1-1")
                start = datetime.fromisoformat(doc_call["started_at"]).astimezone().strftime("%H:%M:%S")
                self.assertIn(f"{start}  0m 37s", text("#phase-calls"))
                self.assertIn(report["summary"], text("#phase-docs"))
                for change in report["changes"]:
                    self.assertIn(change["path"], text("#phase-docs"))
                    self.assertIn(change["reflects"], text("#phase-docs"))

                await pilot.press("tab", "enter")
                self.assertIsInstance(app.screen, ActivityRecord)
                self.assertIn(record[0]["text"], str(app.screen.query_one("#record-text").render()))
                await pilot.press("escape", "tab")
                table = app.query_one("#phase-files")
                self.assertIs(app.focused, table)
                self.assertLessEqual(table.virtual_size.width, table.size.width)
                self.assertEqual(table.row_count, len(files))
                for i, file in enumerate(files):
                    cells = table.get_row_at(i)
                    self.assertEqual(cells[0].plain, file["name"])
                    self.assertEqual(cells[1].plain, f"{file['bytes']:,}")
                await pilot.press("enter")
                self.assertIsInstance(app.screen, ReadOnlyPane)
                self.assertIs(app.focused, app.screen.query_one(VerticalScroll))
                self.assertEqual(str(app.screen.query_one("#record-text").render()),
                                 build.read_artifact(files[0]["path"]))
                await pilot.press("escape")
                self.assertIs(app.focused, table)

                # File and report changes can arrive without changing the phase selection.
                path = control / "artifacts" / "phase-12" / ("z" * 100 + ".txt")
                latest = control / "artifacts" / "phase-12" / report["file"]
                original = latest.read_text()
                latest.write_text(json.dumps({**json.loads(original), "summary": "An updated docs report."}))
                path.write_text("A file written between refreshes.\n")
                try:
                    app.action_refresh()
                    for _ in range(60):
                        if table.row_count == len(files) + 1 and "An updated docs report." in text("#phase-docs"):
                            break
                        await pilot.pause(0.05)
                    self.assertIn("An updated docs report.", text("#phase-docs"))
                    await pilot.pause()
                    self.assertEqual(table.row_count, len(files) + 1)
                    self.assertTrue(table.get_row_at(len(files))[0].plain.endswith("…"))
                    table.move_cursor(row=len(files))
                    await pilot.press("enter")
                    self.assertEqual(app.screen.heading, path.name)
                    self.assertEqual(str(app.screen.query_one("#record-text").render()), path.read_text())
                    await pilot.press("escape")
                finally:
                    path.unlink()
                    latest.write_text(original)

                off = next(i for i, p in enumerate(model["phases"]) if p["number"] == 10)
                phases.focus()
                phases.move_cursor(row=off)
                await pilot.pause()
                self.assertFalse(app.query_one("#phase-docs-heading").display)
                self.assertFalse(app.query_one("#phase-docs").display)

        for width in (80, 160):
            with self.subTest(width=width):
                asyncio.run(drive(width))
