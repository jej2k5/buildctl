"""Exercise terminal callbacks around widget teardown."""
import asyncio
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import Mock


class TerminalWidgetLifecycle(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        try:
            from buildctl_ui import tui
        except ImportError:
            self.skipTest("Textual isn't installed")
        self.tui = tui

    async def test_callbacks_with_widgets_absent(self):
        tui = self.tui

        class QuietApp(tui.BuildctlTUI):
            def action_refresh(self):
                pass

        app = QuietApp(Mock(repo=Path(__file__).parent))
        confirm = tui.Confirm({"label": "Confirm action", "summary": "Example action", "confirm": {"value": "example", "length": 0, "prompt": "Type example"}})
        decide = tui.Decide({"summary": "Example finding"})
        track = tui.ProgressTrack(None, {})
        event = Mock()
        event.value = "example"
        model = {"current": None, "phases": [], "audit": {"ok": True, "sequence": 0, "head": ""}}

        async def drive_callbacks(stage):
            callbacks = (
                (app.render_model, model), (app.render_line, model), (app.render_stop, model),
                (app.render_plan, model), (app.render_setup, model),
                (app.render_phases, model), (app.render_ledger, model), (app.show_phase, 0),
                (app.show_phase_findings, 1), (app.show_phase_calls, []),
                (app.show_phase_files, 1), (app.show_phase_docs, 1), (app.show_activity, 1),
                (app.action_tab, "phases"), (app.refresh_phase_detail,), (app.phase_highlighted, event),
                (confirm.typed, event), (confirm.submitted,), (confirm.sign,),
                (decide.answer,), (decide.ready,), (decide.changed,), (decide.sign,),
                (track.advance,), (track.refresh_progress,),
            )
            for callback, *args in callbacks:
                with self.subTest(stage=stage, callback=callback.__qualname__):
                    result = callback(*args)
                    if asyncio.iscoroutine(result):
                        await result
            app.build.phase_artifacts.assert_not_called()
            app.build.documentation.assert_not_called()
            app.build.audit.assert_not_called()

        await drive_callbacks("before mount")
        async with app.run_test():
            await app.screen.mount(track)
            await app.push_screen(confirm)
            await app.pop_screen()
            await app.push_screen(decide)
            await app.pop_screen()
            await app.screen.remove_children()
            await drive_callbacks("after widget removal")
        await drive_callbacks("after app shutdown")

    async def test_close_during_refresh_twenty_times(self):
        for iteration in range(20):
            with self.subTest(iteration=iteration):
                started, release, finished = Event(), Event(), Event()

                def read_model():
                    started.set()
                    try:
                        if not release.wait(10):
                            raise TimeoutError("Test did not release the model read")
                        return {"isolation": {}}
                    finally:
                        finished.set()

                app = self.tui.BuildctlTUI(Mock(repo=Path(__file__).parent, model=read_model))
                try:
                    async with app.run_test():
                        self.assertTrue(await asyncio.to_thread(started.wait, 5))
                        self.assertFalse(finished.is_set())
                finally:
                    release.set()
                self.assertTrue(await asyncio.to_thread(finished.wait, 5))
                self.assertIsNone(app.model)
