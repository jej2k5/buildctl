"""Exercise lesson decisions through the console and terminal UI."""
import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

from buildctl.supervisor.lesson_drafting import _lesson
from buildctl.supervisor.lesson_requests import LessonRequestStore
from buildctl.supervisor.lesson_repeats import repeat_groups
from buildctl.supervisor.state import StateStore
from buildctl_ui import lessons_view
from buildctl_ui.server import WEB
from tests.test_lesson_repeats import entry
from uitests.test_console import Console


class LessonViews(Console):
    def setUp(self):
        super().setUp()
        # The temporary demo represents an operator session even inside an agent's gate.
        operator = patch.dict(os.environ, {"BUILDCTL_SUBPROCESS_ROLE": ""})
        operator.start()
        self.addCleanup(operator.stop)
        self.requests = LessonRequestStore(self.build.control_root)
        groups = repeat_groups("sample", [entry(1), entry(2)])
        self.key, request = next(iter(groups.items()))
        self.requests.add_requests(groups)
        self.markdown = _lesson({
            "title": "Check boundaries",
            "check": "Check empty input.",
            "body": "Reject empty input before processing it.",
        }, request)
        self.requests.save_request(self.key, {"draft_status": "drafted", "draft": self.markdown})

    def web_view(self):
        status, data = self.request("GET", "/api/lessons")
        self.assertEqual(status, 200, data)
        return data

    def payload(self, action):
        draft = self.web_view()["drafts"][0]
        return {"action": action, "draft": draft["id"], "nonce": draft["nonce"]}

    def test_web_lists_draft_and_evidence_from_cli(self):
        data = self.web_view()
        self.assertEqual(data["drafts"][0]["title"], "Check boundaries")
        self.assertIn("Phase 1, attempt 1: A boundary check is missing.", data["drafts"][0]["evidence"])
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b'href="#/lessons"', page)
        self.assertIn(b'src="lessons.js"', page)

    def test_web_calls_cli_for_approval_and_apply(self):
        with patch.object(self.build, "_command", wraps=self.build._command) as command:
            status, result = self.request("POST", "/api/lessons", self.payload("approve"))
            self.assertEqual(status, 200, result)
            self.assertIn("Queued", result["message"])
            args = command.call_args.args[0]
            self.assertEqual(args[:4], ["lessons", "decide", self.key, "approve"])
            self.assertEqual(args[-1], "--json")
            self.assertFalse((self.build.repo / "lessons").exists())
            self.assertTrue(self.web_view()["pending"])
            status, result = self.request("POST", "/api/lessons", {"action": "apply"})
            self.assertEqual(status, 200, result)
            self.assertEqual(command.call_args.args[0], ["lessons", "apply", "--json"])
        self.assertFalse(self.web_view()["pending"])

    def test_web_calls_cli_for_edit(self):
        payload = self.payload("edit")
        payload["markdown"] = self.markdown.replace("Check boundaries", "Check empty requests")
        payload["note"] = "- Narrower title."
        with patch.object(self.build, "_command", wraps=self.build._command) as command:
            status, result = self.request("POST", "/api/lessons", payload)
        self.assertEqual(status, 200, result)
        argv = command.call_args.args[0]
        self.assertEqual(argv[:4], ["lessons", "decide", self.key, "approve"])
        self.assertFalse(Path(argv[argv.index("--edit") + 1]).exists())
        self.assertEqual(self.web_view()["pending"][0]["title"], "Check empty requests")

    def test_web_stale_nonce_is_a_plain_error(self):
        payload = self.payload("decline")
        self.requests.save_request(self.key, {"draft": self.markdown + "\nCheck whitespace too."})
        status, result = self.request("POST", "/api/lessons", payload)
        self.assertEqual(status, 409)
        self.assertIn("Refresh Lessons and review it again.", result["error"])
        self.assertFalse(self.requests.read_declines())

    def test_web_keeps_the_cli_operator_guard(self):
        payload = self.payload("approve")
        with patch.dict(os.environ, {"BUILDCTL_SUBPROCESS_ROLE": "reviewer"}):
            status, result = self.request("POST", "/api/lessons", payload)
        self.assertEqual(status, 409)
        self.assertIn("Only an operator", result["error"])
        self.assertFalse(self.web_view()["pending"])

    def test_web_renders_evidence_and_follows_cli_json_for_apply(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is needed to render the web view in this test")
        draft = self.web_view()
        status, result = self.request("POST", "/api/lessons", self.payload("approve"))
        self.assertEqual(status, 200, result)
        source = (WEB / "lessons.js").read_text()
        harness = """
const document = { addEventListener() {} };
const esc = (value) => String(value);
""" + source + """
const views = JSON.parse(process.argv[1]);
for (const view of views) {
  L.view = view;
  console.log(viewLessons());
  console.log("END VIEW");
}
"""
        data = self.web_view()
        self.assertTrue(data["apply_allowed"])
        store = StateStore(self.build.control_root)
        state = store.load()
        state.status = "running"
        store.save(state)
        refused = self.web_view()
        self.assertFalse(refused["apply_allowed"])
        output = subprocess.run([node, "-e", harness, json.dumps([draft, data, refused])],
                                text=True, capture_output=True, check=True).stdout
        draft_html, allowed_html, refused_html, _ = output.split("END VIEW")
        self.assertIn("A boundary check is missing.", draft_html)
        self.assertIn("Reject empty input", draft_html)
        self.assertNotIn("data-lesson-apply", draft_html)
        self.assertIn("Apply pending lessons", allowed_html)
        self.assertIn("Check boundaries", refused_html)
        self.assertIn(refused["apply_reason"], refused_html)
        self.assertNotIn("data-lesson-apply", refused_html)

    def test_terminal_lists_evidence_and_calls_cli_for_decline(self):
        self.terminal_decline(change_draft=False)

    def test_terminal_stale_nonce_is_a_plain_error(self):
        self.terminal_decline(change_draft=True)

    def terminal_decline(self, *, change_draft):
        try:
            from buildctl_ui.tui import BuildctlTUI
            from textual.widgets import Button, RadioButton, Static
        except ImportError:
            self.skipTest("Textual is not installed")

        async def drive():
            app = BuildctlTUI(self.build)
            async with app.run_test(size=(130, 45)) as pilot:
                await pilot.press("7")
                for _ in range(80):
                    await pilot.pause(0.04)
                    if app.query("#lesson-decide-0"):
                        break
                text = "\n".join(str(w.render()) for w in app.query("#lessons-list Static"))
                self.assertIn("A boundary check is missing.", text)
                self.assertIn("Reject empty input", text)
                status = app.query_one("#lessons-result", Static)
                app.query_one("#lesson-decide-0", Button).press()
                await pilot.pause()
                if change_draft:
                    self.requests.save_request(self.key, {"draft": self.markdown + "\nCheck whitespace too."})
                next(b for b in app.screen.query(RadioButton) if b.name == "decline").value = True
                await pilot.pause()
                app.screen.query_one("#lesson-sign", Button).press()
                expected = "Refresh Lessons and review it again." if change_draft else "Draft declined."
                for _ in range(80):
                    await pilot.pause(0.04)
                    if expected in str(status.render()):
                        break
                self.assertIn(expected, str(status.render()))
                self.assertEqual(self.key in self.requests.read_declines(), not change_draft)

        with patch.object(self.build, "_command", wraps=self.build._command) as command:
            asyncio.run(drive())
        self.assertTrue(any(call.args[0][:4] == ["lessons", "decide", self.key, "decline"]
                            for call in command.call_args_list))

    def test_terminal_apply_button_follows_cli_json(self):
        try:
            from buildctl_ui.tui import BuildctlTUI
            from textual.widgets import Button
        except ImportError:
            self.skipTest("Textual is not installed")
        lessons_view.act(self.build, self.payload("approve"))
        store = StateStore(self.build.control_root)
        state = store.load()
        state.status = "running"
        store.save(state)

        async def drive():
            app = BuildctlTUI(self.build)
            async with app.run_test(size=(130, 45)) as pilot:
                await pilot.press("7")
                pane = app.query_one("#lessons-view")
                for _ in range(80):
                    await pilot.pause(0.04)
                    if pane.data and not pane.busy:
                        break
                self.assertFalse(pane.data["apply_allowed"])
                self.assertFalse(app.query("#lessons-apply"))
                state.status = "idle"
                store.save(state)
                app.query_one("#lessons-refresh", Button).press()
                for _ in range(80):
                    await pilot.pause(0.04)
                    if app.query("#lessons-apply"):
                        break
                self.assertTrue(pane.data["apply_allowed"])
                self.assertTrue(app.query("#lessons-apply"))

        asyncio.run(drive())
