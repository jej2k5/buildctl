import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import main
from buildctl.supervisor import evidence
from buildctl.supervisor.budget import BudgetLedger
from buildctl.supervisor.usage import UsageLog

from .helpers import git
from . import test_evidence as fixtures


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.project = fixtures.WholePhaseTests()
        self.project.setUp()
        self.addCleanup(self.project.doCleanups)
        self.supervisor = self.project.supervisor()
        self.control = self.project.control

    def _phase(self):
        for role, fixture in (("implementer", fixtures.CODEX_FIXTURE), ("reviewer", fixtures.CLAUDE_FIXTURE)):
            executable = Path(self.supervisor.config["roles"][role]["command"][0])
            with executable.open("a") as stream:
                stream.write(fixtures.replay(fixture))
                if role == "reviewer":
                    result = json.loads(fixture.read_text().splitlines()[-1])
                    stream.write(f"event = {result!r}\n")
                    stream.write('event["result"] = json.dumps(report)\nprint(json.dumps(event))\n')
        self.supervisor.run(until=1)

    def _rows(self):
        return [json.loads(line) for line in (self.control / "usage.jsonl").read_text().splitlines()]

    def _costs(self):
        output = io.StringIO()
        with patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(self.control)}), contextlib.redirect_stdout(output):
            self.assertEqual(main(["--repo", str(self.project.repo), "costs"]), 0)
        return output.getvalue()

    def test_finished_streams_and_receipt(self):
        self._phase()
        rows = self._rows()
        self.assertEqual(len(rows), 2)
        codex, claude = rows
        self.assertEqual((codex["phase"], codex["operation_id"], codex["role"], codex["cli"],
                          codex["reserved_usd"]), (1, "phase-1:implement:1", "implementer", "codex", 2.0))
        self.assertTrue(codex["at"].endswith("+00:00"))
        self.assertEqual(codex["reported_usage"], {"source": "agent_reported", "input_tokens": 103172,
                                                   "cached_input_tokens": 94720, "cache_write_input_tokens": 0,
                                                   "output_tokens": 414})
        self.assertEqual(claude["reported_usage"]["reported_cost_usd"], 3.1711002)
        head = git(self.project.repo, "rev-parse", "HEAD")
        receipt = evidence.show(self.project.repo, head)
        operations = receipt["attempts"][0]["operations"]
        self.assertEqual({row["cli"]: row["reported_usage"] for row in rows},
                         {row["cli"]: row["reported_usage"] for row in operations})
        self.assertTrue(evidence.verify(self.project.repo, head)["status"].startswith("verified"))
        self.assertIn("Total | Calls 2 | Flat $4.00 | Reported $3.1711002", self._costs())
        self.assertIn("codex tokens | input 103,172 | cached input 94,720", self._costs())
        usage_path = self.control / "usage.jsonl"
        log = usage_path.read_bytes()
        usage_path.unlink()
        costs = self._costs()
        self.assertIn("Read from agent records for phases 1.", costs)
        self.assertIn("Total | Calls 2 | Flat $4.00 | Reported $3.1711002", costs)
        usage_path.write_bytes(log)
        evidence.prune_records(self.control, 1)
        self.assertIn("Total | Calls 2 | Flat $4.00 | Reported $3.1711002", self._costs())

    def test_missing_usage_and_legacy_records(self):
        executable = Path(self.supervisor.config["roles"]["implementer"]["command"][0])
        executable.write_text(executable.read_text().replace(
            '"usage": {"input_tokens": 3, "output_tokens": 1}', '"usage": {}'))
        self.supervisor.run(until=1)
        rows = self._rows()
        self.assertEqual([row["reported_usage"] for row in rows],
                         [{"source": "not_reported"}, {"source": "not_reported"}])
        ledger = BudgetLedger(self.control, daily_limit=10)
        self.assertEqual(ledger.spent_today(), 4.0)
        ledger_path = ledger.path
        self.assertTrue(all(set(json.loads(line)) == {"at", "provider", "phase", "operation_id", "cost_usd"}
                            for line in ledger_path.read_text().splitlines()))

        head = git(self.project.repo, "rev-parse", "HEAD")
        manifest = evidence.show(self.project.repo, head)
        for attempt in manifest["attempts"]:
            for operation in attempt["operations"]:
                operation.pop("reported_usage")
        branch = evidence.EvidenceBranch(self.project.repo, ref="refs/heads/old-receipt")
        branch.append(manifest, self.control / "old")
        with patch.object(evidence, "resolve_branch", return_value=branch):
            self.assertTrue(evidence.verify(self.project.repo, head)["status"].startswith("verified"))

        usage = UsageLog(ledger)
        usage.path.unlink()
        ledger.reserve("review", 2, "new-review", 2.0)
        output = self.control / "review"
        usage.operations[output] = (2, "new-review")
        usage.append(output, "reviewer", "claude", {"reported_cost_usd": 5, "input_tokens": 40,
                                                   "cache_read_input_tokens": 30,
                                                   "cache_creation_input_tokens": 10})
        costs = self._costs()
        self.assertIn("Read from agent records for phases 1.", costs)
        self.assertIn("Pruned attempts are missing", costs)
        self.assertIn("Total | Calls 3 | Flat $6.00 | Reported $5.00", costs)
        self.assertIn("claude tokens | input 40 | cached input 30 | cache write 10", costs)

    def test_launch_failure_writes_no_usage(self):
        executable = Path(self.supervisor.config["roles"]["implementer"]["command"][0])
        executable.write_text("#!/missing-interpreter-for-test\n")
        with self.assertRaises(FileNotFoundError):
            self.supervisor.run(until=1)
        self.assertFalse((self.control / "usage.jsonl").exists())

    def test_recording_off_keeps_a_usage_row_per_call(self):
        self.supervisor = self.project.supervisor(recording="off")
        self.supervisor.run(until=1)
        self.assertFalse((self.control / "records").exists())
        self.assertEqual([row["reported_usage"] for row in self._rows()],
                         [{"source": "not_reported"}, {"source": "not_reported"}])
