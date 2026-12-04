import asyncio
import unittest
from unittest.mock import Mock


class TerminalLifecycleTests(unittest.TestCase):
    def test_phase_callbacks_without_mounted_tabs(self):
        try:
            from textual.widgets import DataTable
            from textual.widgets.data_table import RowKey
        except ImportError:
            self.skipTest("Textual isn't installed")
        from buildctl_ui.tui import BuildctlTUI

        class EmptyTUI(BuildctlTUI):
            def compose(self):
                yield DataTable(id="phases")

            def on_mount(self, event):
                event.prevent_default()

        app = EmptyTUI(Mock())

        def call_callbacks(table):
            app.phase_highlighted(DataTable.RowHighlighted(table, 0, RowKey("0")))
            app.refresh_phase_detail()

        call_callbacks(DataTable(id="phases"))

        async def drive():
            async with app.run_test():
                call_callbacks(app.query_one("#phases", DataTable))

        asyncio.run(drive())
