import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation, main
from buildctl.supervisor.budget import BudgetLedger, LimitExceeded
from buildctl.supervisor.phases import ConfigurationError, validate_config
from buildctl.supervisor.usage import UsageLog

from . import test_evidence as fixtures


class ReportedChargeTests(unittest.TestCase):
    def test_topup_shape_and_daily_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = BudgetLedger(Path(directory), daily_limit=4)
            usage = UsageLog(ledger)
            output = Path(directory) / "result"
            for operation_id, reported in (("low", 1), ("missing", None), ("high", 5)):
                ledger.reserve("review", 1, operation_id, 1.5 if operation_id == "high" else 1)
                usage.operations[output] = (1, operation_id)
                usage.append(output, "reviewer", "claude", {"reported_cost_usd": reported})
            ledger.charge_reported("high", 5)
            *reservations, topup = ledger._entries()
            self.assertEqual([row["operation_id"] for row in reservations], ["low", "missing", "high"])
            self.assertEqual(set(topup), {"at", "provider", "phase", "operation_id", "cost_usd"})
            self.assertEqual((topup["provider"], topup["phase"], topup["operation_id"], topup["cost_usd"]),
                             ("reported_topup", 1, "high:topup", 3.5))
            self.assertEqual(ledger.spent_today(), 7)
            with self.assertRaisesRegex(LimitExceeded, "daily cost limit"):
                ledger.reserve("review", 2, "blocked", 0)


class PhaseCostCliTests(unittest.TestCase):
    def setUp(self):
        self.project = fixtures.WholePhaseTests()
        self.project.setUp()
        self.addCleanup(self.project.doCleanups)
        self.supervisor = self.project.supervisor()

    def _cli(self, *args):
        output = io.StringIO()
        with patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(self.project.control)}):
            with patch("buildctl.buildctl.Supervisor", return_value=self.supervisor), \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                code = main(["--repo", str(self.project.repo), *args])
        return code, output.getvalue()

    def test_phase_stop_and_one_nonce_bound_grant(self):
        self.supervisor.config["limits"]["max_phase_cost_usd"] = 1
        with self.assertRaisesRegex(HumanEscalation, "PHASE_COST_LIMIT"):
            self.supervisor.run(until=1)
        state = self.supervisor.store.load()
        self.assertFalse(state.operations)
        self.assertIn("needs", state.escalation_detail)
        self.assertEqual(self.supervisor.status()["phase_cost_remaining_usd"], 1)
        nonce = state.extra_attempt_grant.nonce
        self.assertNotEqual(self._cli("retry", "--extra-phase-cost-usd", "1", "--nonce", "wrong")[0], 0)
        self.assertEqual(self._cli("retry", "--extra-phase-cost-usd", "1", "--nonce", nonce)[0], 0)
        self.assertNotEqual(self._cli("retry", "--extra-phase-cost-usd", "1", "--nonce", nonce)[0], 0)
        with self.assertRaisesRegex(HumanEscalation, "PHASE_COST_LIMIT"):
            self.supervisor.run(until=1)
        status = self.supervisor.status()
        self.assertEqual((status["phase_cost_usd"], status["phase_cost_remaining_usd"]), (2, 0))
        self.assertEqual([row["provider"] for row in self.supervisor.budget._entries()], ["implementation"])
        self.assertTrue(any(row["extra_phase_cost_usd"] == 1
                            for row in self.supervisor.store.load().history
                            if row["event"] == "retry_authorized"))

    def test_prior_attempt_topup_counts_against_the_phase_cap(self):
        ledger = self.supervisor.budget
        ledger.reserve("review", 1, "past-review", 2)
        ledger.charge_reported("past-review", 3.25)
        ledger.reserve("review", 2, "other-phase", 2)
        self.supervisor.config["limits"]["max_phase_cost_usd"] = 5
        with self.assertRaisesRegex(HumanEscalation, "PHASE_COST_LIMIT"):
            self.supervisor.run(until=1)
        status = self.supervisor.status()
        self.assertEqual((status["phase_cost_usd"], status["phase_cost_remaining_usd"]), (3.25, 1.75))
        self.assertFalse(self.supervisor.store.load().operations)

    def test_config_without_a_phase_cap_still_runs(self):
        self.supervisor.run(until=1)
        self.assertEqual(self.supervisor.store.load().completed_phases, [1])
        self.assertEqual(self.supervisor.budget.phase_spend(1), 4)

    def test_config_rejects_invalid_phase_caps(self):
        config = self.supervisor.config
        for value in (-1, True, None, "5", float("inf"), float("nan")):
            with self.subTest(value=value), self.assertRaisesRegex(ConfigurationError, "max_phase_cost_usd"):
                config["limits"]["max_phase_cost_usd"] = value
                validate_config(config, self.project.repo)
        config["limits"]["max_phase_cost_usd"] = 0
        validate_config(config, self.project.repo)

    def test_drift_uses_only_the_last_five_calls_of_each_kind(self):
        ledger, usage = self.supervisor.budget, self.supervisor.usage
        output = self.project.control / "result"
        for index, reported in enumerate((5, 5, 5, 5, 5, 0)):
            operation_id = f"review-call-{index}"
            ledger.reserve("review", 1, operation_id, 2)
            usage.operations[output] = (1, operation_id)
            usage.append(output, "reviewer", "claude", {"reported_cost_usd": reported})
            status = json.loads(self._cli("status")[1])
            costs = self._cli("costs")[1]
            self.assertNotIn("phase_cost_remaining_usd", status)
            if index == 4:
                self.assertIn("average of $5.00", status["cost_notices"][0])
                self.assertIn("average of $5.00", costs)
            else:
                self.assertEqual(status["cost_notices"], [])
                self.assertNotIn("more than twice", costs)
