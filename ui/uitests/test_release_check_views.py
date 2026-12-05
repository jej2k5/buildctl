"""Both sign-off views render the release-check answer from the CLI."""
import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

from buildctl.supervisor.state import StateStore
from buildctl_ui.server import WEB
from buildctl_ui.words import ACTIVITY_WORDS, HEARTBEAT_WORDS, PHASE_DETAIL_WORDS
from uitests.test_console import Console

CASES = (
    ("passed", "clear", "Release check passed for this commit."),
    ("failed", "caution", "Release check failed at install."),
    ("stale", "caution", "Release check ran for a different commit."),
    ("none", "caution", "No release check for this commit."),
)


class ReleaseCheckViews(Console):
    def setUp(self):
        super().setUp()
        self.assertNotIn("release_check", self.model())
        store = StateStore(self.build.control_root)
        state = store.load()
        self.commit = state.governance_sha
        state.pending_approval.checkpoint = "mvp_completion"
        state.pending_approval.state_generation = state.generation
        state.escalation_detail = "mvp_completion"
        store.save(state)
        self.report = self.build.control_root / "release-check.json"

    def models(self):
        open_path = Path.open

        def guarded(path, *args, **kwargs):
            if path == self.report:
                raise AssertionError("the UI opened the release-check file")
            return open_path(path, *args, **kwargs)

        for status, aspect, message in CASES:
            result = "failed" if status == "failed" else "passed"
            if status == "none":
                self.report.unlink()
            else:
                self.report.write_text(json.dumps({
                    "commit": "1" * 40 if status == "stale" else self.commit,
                    "status": result, "output_dir": "/tmp/check-output",
                    "steps": [{"name": "install", "status": result}],
                }))
            with patch.object(Path, "open", guarded):
                model = self.model()
            self.assertEqual(model["release_check"], {"aspect": aspect, "message": message})
            yield model, aspect, message

    def test_web_sign_off(self):
        if not shutil.which("node"):
            self.skipTest("Node is needed to render the browser templates")
        source = (WEB / "app.js").read_text().split("// ---------- start ----------")[0]
        script = """
const assert = require("node:assert/strict");
for (const [model, aspect, message] of cases) {
  S.model = model;
  const signOff = viewStop(model);
  assert.ok(signOff.includes('#sig-' + aspect + '"/></svg> ' + message));
}
"""
        prelude = (
            "const document = {addEventListener() {}}; const window = {addEventListener() {}};\n"
            f"const ACTIVITY_WORDS = {json.dumps(ACTIVITY_WORDS)};\n"
            f"const HEARTBEAT_WORDS = {json.dumps(HEARTBEAT_WORDS)};\n"
            f"const PHASE_DETAIL_WORDS = {json.dumps(PHASE_DETAIL_WORDS)};\n"
            f"const cases = {json.dumps(list(self.models()))};\n"
        )
        rendered = subprocess.run(["node", "-"], input=prelude + source + script, text=True, capture_output=True)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)

    def test_terminal_sign_off(self):
        try:
            from buildctl_ui.tui import BuildctlTUI
            from textual.widgets import Static
        except ImportError:
            self.skipTest("Textual isn't installed")

        models = list(self.models())

        async def drive():
            app = BuildctlTUI(self.build)
            async with app.run_test(size=(100, 35)) as pilot:
                await pilot.pause()
                for model, aspect, message in models:
                    await app.render_stop(model)
                    lines = app.query_one("#stop-view").query(Static)
                    matching = [line for line in lines if message in str(line.render())]
                    self.assertEqual(len(matching), 1)
                    self.assertTrue(matching[0].has_class(aspect))

        asyncio.run(drive())
