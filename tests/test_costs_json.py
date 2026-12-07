import contextlib
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from buildctl.buildctl import main
from buildctl.supervisor.budget import BudgetLedger
from buildctl.supervisor.usage import UsageLog

from .helpers import git


class CostsJsonTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name)
        git(self.repo, "init")
        self.control = self.repo / "control"

    def costs(self, *options):
        result = io.StringIO()
        with patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(self.control)}), contextlib.redirect_stdout(result):
            self.assertEqual(main(["--repo", str(self.repo), "costs", *options]), 0)
        return result.getvalue()

    def test_empty_build_and_text_output(self):
        self.assertEqual(self.costs(), "Total | Calls 0 | Flat not reported | Reported not reported\n")
        report = json.loads(self.costs("--json"))
        self.assertEqual(report["phases"], {})
        self.assertEqual(report["total"], {"calls": 0, "flat_usd": None, "reported_usd": None,
                                           "missing_reported_dollars": False, "tokens_by_cli": {}})
        self.assertEqual(report["notices"], [])
        self.assertFalse(self.control.exists())

    def test_totals_tokens_partial_and_notices(self):
        ledger = BudgetLedger(self.control, 100)
        usage = UsageLog(ledger)
        for phase, cli, count in [(1, "claude", 5), (1, "codex", 1), (2, "codex", 1), (3, "claude", 1)]:
            for index in range(count):
                identity = f"{phase}-{cli}-{index}"
                ledger.reserve("review" if phase == 1 and cli == "claude" else "implementation",
                               phase, identity, 2)
                output = self.control / identity
                usage.operations[output] = (phase, identity)
                agent = {"input_tokens": 100}
                if cli == "claude":
                    agent["reported_cost_usd"] = 5 if phase == 1 else 0
                usage.append(output, "reviewer", cli, agent)
        report = json.loads(self.costs("--json"))
        mixed, tokens, zero = [report["phases"][str(i)] for i in (1, 2, 3)]
        self.assertEqual((mixed["calls"], mixed["flat_usd"], mixed["reported_usd"]), (6, 12, 25))
        self.assertTrue(mixed["missing_reported_dollars"])
        self.assertEqual(tokens["tokens_by_cli"]["codex"]["input_tokens"], 100)
        self.assertIsNone(tokens["reported_usd"])
        self.assertTrue(tokens["missing_reported_dollars"])
        self.assertEqual(zero["reported_usd"], 0)
        self.assertFalse(zero["missing_reported_dollars"])
        self.assertEqual(report["total"]["flat_usd"], 16)
        self.assertEqual(report["total"]["reported_usd"], 25)
        today = datetime.now(timezone.utc).date().isoformat()
        if all(json.loads(line)["at"].startswith(today) for line in usage.path.read_text().splitlines()):
            self.assertEqual(report["today"], report["total"])
        self.assertIn("more than twice the flat rate of $2.00", report["notices"][0])
        self.assertIn("Phase 1 | Calls 6 | Flat $12.00 | Reported $25.00\n", self.costs())
        self.assertIn("Phase 2 | Calls 1 | Flat $2.00 | Reported not reported\n", self.costs())

    def test_pruned_records_warning(self):
        (self.control / "records" / "phase-4").mkdir(parents=True)
        report = json.loads(self.costs("--json"))
        self.assertEqual(report["phases"]["4"]["calls"], 0)
        self.assertEqual(report["notices"], ["Read from agent records for phases 4.",
                                             "Pruned attempts are missing from those phases."])
        self.assertIsNone(report["today"])
