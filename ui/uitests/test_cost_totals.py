import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from buildctl.supervisor.budget import BudgetLedger
from buildctl.supervisor.usage import UsageLog
from buildctl_ui.actions import Build
from buildctl_ui.demo import build_temporary
from buildctl_ui.server import WEB
from buildctl_ui.words import ACTIVITY_WORDS, HEARTBEAT_WORDS, PHASE_DETAIL_WORDS


class CostTotalsTests(unittest.TestCase):
    def setUp(self):
        repo, control = build_temporary("fresh")
        self.addCleanup(shutil.rmtree, repo.parent)
        self.build = Build.open(repo, control)

    def book_calls(self):
        ledger = BudgetLedger(self.build.control_root, 100)
        usage = UsageLog(ledger)
        for phase, cli, count in [(0, "claude", 5), (1, "codex", 1), (2, "claude", 1), (2, "codex", 1)]:
            for index in range(count):
                identity = f"{phase}-{cli}-{index}"
                ledger.reserve("review" if phase == 0 else "implementation", phase, identity, 2)
                output = self.build.control_root / identity
                usage.operations[output] = (phase, identity)
                reported = {"reported_cost_usd": 5} if cli == "claude" else {"input_tokens": 20}
                usage.append(output, "reviewer", cli, reported)

    def test_model_sources_totals_only_from_cli(self):
        self.book_calls()
        # The existing inspect model reads the budget separately for the spending cap.
        from buildctl.supervisor.inspect import inspect

        inspected = inspect(self.build.repo, self.build.control_root)
        open_path = Path.open

        def guarded_open(path, *args, **kwargs):
            self.assertNotIn(path.name, {"usage.jsonl", "costs.jsonl"})
            return open_path(path, *args, **kwargs)

        with patch("buildctl_ui.actions.inspect", return_value=inspected), patch.object(Path, "open", guarded_open):
            model = self.build.model()
        self.assertEqual(model["cost_report"]["total"]["reported_usd"], 30)
        self.assertEqual(model["cost_report"]["total"]["flat_usd"], 16)

    @unittest.skipUnless(shutil.which("node"), "Node renders the browser templates")
    def test_web_cost_columns_and_progress(self):
        empty = self.build.model()
        self.book_calls()
        model = self.build.model()
        source = (WEB / "app.js").read_text().split("// ---------- start ----------")[0]
        prelude = "const document = {addEventListener() {}}; const window = {addEventListener() {}};\n"
        for name, value in {"ACTIVITY_WORDS": ACTIVITY_WORDS, "PHASE_DETAIL_WORDS": PHASE_DETAIL_WORDS,
                            "HEARTBEAT_WORDS": HEARTBEAT_WORDS, "model": model, "empty": empty}.items():
            prelude += f"const {name} = {json.dumps(value)};\n"
        script = r"""
const assert = require("node:assert/strict");
assert.match(viewPhases(empty), /Flat \$0\.00 · Reported not reported/);
const phases = viewPhases(model);
assert.match(phases, />Flat<.*>Reported</);
assert.match(phases, /reported-0">\$25\.00</);
assert.match(phases, /reported-1">not reported</);
assert.match(phases, /reported-2">\$5\.00 \(partial\)</);
const progress = costList(model);
assert.match(progress, /Flat \$16\.00 · Reported \$30\.00 \(partial\)/);
assert.match(progress, /more than twice the flat rate/);
assert.match(progress, /Flat \$2\.00 · Reported not reported/);
"""
        result = subprocess.run(["node", "-"], input=prelude + source + script, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_terminal_cost_columns_and_progress(self):
        from textual.widgets import DataTable, Static
        from buildctl_ui.tui import BuildctlTUI

        empty = self.build.model()
        self.book_calls()
        model = self.build.model()

        async def check():
            app = BuildctlTUI(self.build)
            with patch.object(app, "action_refresh"):
                async with app.run_test(size=(100, 40)):
                    await app.render_model(empty)
                    self.assertIn("Flat $0.00 · Reported not reported",
                                  str(app.query_one("#phase-cost-totals", Static).render()))
                    await app.render_model(model)
                    table = app.query_one("#phases", DataTable)
                    self.assertEqual([str(column.label) for column in table.columns.values()][-3:-1],
                                     ["Flat", "Reported"])
                    self.assertEqual(table.get_row("0")[-3:-1], ["$10.00", "$25.00"])
                    self.assertEqual(table.get_row("1")[-3:-1], ["$2.00", "not reported"])
                    self.assertEqual(table.get_row("2")[-3:-1], ["$4.00", "$5.00 (partial)"])
                    progress = "\n".join(str(widget.render()) for widget in app.query("#line-view Static"))
                    self.assertIn("Flat $16.00 · Reported $30.00 (partial)", progress)
                    self.assertIn("more than twice the flat rate", progress)

        asyncio.run(check())
