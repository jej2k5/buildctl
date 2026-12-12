"""Check lesson trends and operator actions in both screens."""
import asyncio
import json
import os
import shutil
import subprocess
from contextlib import asynccontextmanager
from unittest.mock import patch

from buildctl.supervisor.lesson_files import Evidence, new_lesson
from buildctl_ui.server import WEB
from uitests.test_console import Console


REASON = "The check now runs before review."
SUGGESTION = {
    "id": "suggestion-one", "nonce": "current", "lesson_id": "L-1",
    "title": "Check boundaries", "shared_id": "S-sample-1",
    "evidence": [{"project": "peer", "phase": 4, "attempt": 2,
                  "finding": {"claim": "An empty request passes validation.", "kind": "regression"}}],
}
LABELS = ("Still recurring", "Fading", "Gone", "No matching call in 60 days.", "Often overruled.")


def catalog():
    before = {"count": 2, "first_review": 0, "after_fix_round": 2, "unknown_timing": 0}
    return {"lessons": [
        {"id": f"L-{index}", "title": f"Boundary check {index}", "kind": "lesson", "status": "active",
         "measurement": {
             "trend": trend, "before_pin": before,
             "after_pin": {"count": count, "first_review": count, "after_fix_round": 0, "unknown_timing": 0},
             "delivered": 6, "cited": 5, "overruled": 3,
             "often_overruled": index == 1, "unmatched_60_days": index == 3,
         }}
        for index, (trend, count) in enumerate(zip(LABELS[:3], (2, 1, 0)), 1)
    ]}


class LessonTrends(Console):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"BUILDCTL_SUBPROCESS_ROLE": ""}))
        self.real_list = False
        self.suggestions = [SUGGESTION]
        self.original_command = self.build._command
        self.command = self.enterContext(patch.object(self.build, "_command", side_effect=self.cli_command))

    def cli_command(self, args):
        if args == ["lessons", "list", "--json"] and not self.real_list:
            return ["/bin/echo", json.dumps(catalog())]
        if args == ["lessons", "suggestions", "--json"]:
            return ["/bin/echo", json.dumps({"ok": True, "suggestions": self.suggestions})]
        if args[:3] == ["lessons", "suggestions", "decide"]:
            self.suggestions = []
            return ["/bin/echo", json.dumps({"ok": True, "lesson": SUGGESTION["shared_id"]})]
        return self.original_command(args)

    def web_data(self):
        status, data = self.request("GET", "/api/lessons")
        self.assertEqual(status, 200, data)
        return data

    def web(self, script):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is needed to exercise the web lesson controls")
        harness = """
const handlers = {};
const document = { addEventListener(name, callback) { handlers[name] = callback; }, querySelector() {} };
const S = { route: { view: "lessons" } };
const esc = String;
const render = () => {};
const api = async (path, options) => {
  if (options) console.log(options.body);
  return { body: JSON.parse(process.argv[1]) };
};
function click(attribute, dataset = {}) {
  handlers.click({ target: { closest: (selector) => selector.includes(attribute) ?
    { dataset, hasAttribute: (name) => name === attribute } : null } });
}
""" + (WEB / "lessons.js").read_text() + "\nL.view = JSON.parse(process.argv[1]);\n" + script
        result = subprocess.run([node, "-e", harness, json.dumps(self.web_data())],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    @asynccontextmanager
    async def terminal(self):
        try:
            from buildctl_ui.tui import BuildctlTUI
        except ImportError:
            self.skipTest("Textual is not installed")
        app = BuildctlTUI(self.build)
        async with app.run_test(size=(130, 45)) as pilot:
            await pilot.press("7")
            await self.wait_for(pilot, lambda: not app.query_one("#lessons-view").busy
                                and app.query("#lessons-list Static"))
            yield app, pilot

    async def wait_for(self, pilot, condition):
        for _ in range(100):
            await pilot.pause(0.04)
            if condition():
                return
        self.fail("The Lessons screen did not finish the requested action.")

    def assert_called(self, *args):
        self.command.assert_any_call(["lessons", *args, "--json"])

    def make_retirable_lesson(self):
        self.real_list = True
        folder = self.build.repo / "lessons"
        folder.mkdir()
        path = folder / "L-1.md"
        path.write_bytes(new_lesson(
            path, id="L-1", title="Check boundaries", kind="lesson", status="active",
            decided="2025-01-02", check="Check the boundary.", languages=("python",),
            paths=("src/**",), roles=("reviewer",), body="Validate the boundary before use.\n",
            evidence=(Evidence("sample", 2, "regression", "Missing boundary check"),),
        ).raw)
        return path

    def test_shows_recurring_fading_gone_in_web(self):
        html = self.web("console.log(viewLessons());")
        for label in (*LABELS, "2 on first review", "2 after a fix round"):
            self.assertIn(label, html)
        self.assert_called("list")

    def test_shows_recurring_fading_gone_in_terminal(self):
        async def drive():
            async with self.terminal() as (app, _):
                rendered = "\n".join(str(widget.render()) for widget in app.query("#lessons-list Static"))
                for label in LABELS:
                    self.assertIn(label, rendered)
        asyncio.run(drive())
        self.assert_called("list")

    def test_suggestion_calls_cli_in_web(self):
        html = self.web("console.log(viewLessons());")
        self.assertIn("Check boundaries", html)
        self.assertIn("An empty request passes validation.", html)
        self.assertIn("Approve sharing", html)
        payload = json.loads(self.web("""
click("data-lesson-suggestion", { lessonSuggestion: "suggestion-one", answer: "approve" });
"""))
        status, response = self.request("POST", "/api/lessons", payload)
        self.assertEqual(status, 200, response)
        self.assertIn("Wrote S-sample-1", response["message"])
        self.assert_called("suggestions")
        self.assert_called("suggestions", "decide", SUGGESTION["id"], "approve", "--nonce=current")

    def test_suggestion_calls_cli_in_terminal(self):
        async def drive():
            async with self.terminal() as (app, pilot):
                rendered = "\n".join(str(widget.render()) for widget in app.query("#lessons-list Static"))
                self.assertIn("Share as S-sample-1", rendered)
                self.assertIn("An empty request passes validation.", rendered)
                app.query_one("#suggestion-approve-0").press()
                await self.wait_for(pilot, lambda: not app.query("#suggestion-approve-0"))
                self.assertIn("Wrote S-sample-1", str(app.query_one("#lessons-result").render()))
        asyncio.run(drive())
        self.assert_called("suggestions")
        self.assert_called("suggestions", "decide", SUGGESTION["id"], "approve", "--nonce=current")

    def test_retire_calls_cli_in_web_and_waits_for_apply(self):
        path = self.make_retirable_lesson()
        original = path.read_bytes()
        payload = json.loads(self.web("""
click("data-lesson-retire", { lessonRetire: "L-1" });
handlers.input({target: {id: "retirement-reason", value: "The check now runs before review.", dataset: {}}});
click("data-lesson-retire-confirm");
"""))
        status, response = self.request("POST", "/api/lessons", payload)
        self.assertEqual(status, 200, response)
        self.assertIn("Queued retirement of L-1 for apply.", response["message"])
        self.assert_called("retire", "L-1", f"--reason={REASON}")
        self.assertEqual(path.read_bytes(), original)
        data = self.web_data()
        self.assertIn(REASON, data["pending"][0]["body"])
        self.assertFalse(data["lessons"][0]["can_retire"])

    def test_retire_calls_cli_in_terminal(self):
        self.make_retirable_lesson()

        async def drive():
            async with self.terminal() as (app, pilot):
                app.query_one("#lesson-retire-0").press()
                await self.wait_for(pilot, lambda: app.screen.query("#retirement-reason"))
                app.screen.query_one("#retirement-reason").load_text(REASON)
                await self.wait_for(pilot, lambda: not app.screen.query_one("#retirement-confirm").disabled)
                app.screen.query_one("#retirement-confirm").press()
                await self.wait_for(pilot, lambda: "Queued retirement" in str(app.query_one("#lessons-result").render()))
        asyncio.run(drive())
        self.assert_called("retire", "L-1", f"--reason={REASON}")

    def test_cli_error_appears_in_plain_words(self):
        message = "No active lesson has ID L-1."
        status, response = self.request("POST", "/api/lessons", {"action": "retire", "id": "L-1", "reason": REASON})
        self.assertEqual(status, 409)
        self.assertEqual(response["error"], message)

        async def drive():
            async with self.terminal() as (app, pilot):
                app.query_one("#lessons-view").submit({"action": "retire", "id": "L-1", "reason": REASON})
                await self.wait_for(pilot, lambda: message in str(app.query_one("#lessons-result").render()))
        asyncio.run(drive())
