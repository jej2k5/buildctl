import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation, Supervisor
from buildctl.supervisor.gates import GateResult
from buildctl.supervisor.git import GitManager
from buildctl.supervisor.inspect import explain
from buildctl.supervisor.isolation import FakeIsolationBackend
from buildctl.supervisor.levers import REMEDIATION_NO_PROGRESS, grant_matches
from buildctl.supervisor.state import BuildState, StateStore
from tests.helpers import repository


class NoProgressTests(unittest.TestCase):
    def setUp(self):
        directory, repo = repository()
        self.addCleanup(directory.cleanup)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        supervisor = Supervisor.__new__(Supervisor)
        self.supervisor = supervisor
        supervisor.root = supervisor.snapshot = repo
        supervisor.control_root = root / "control"
        supervisor.control_root.mkdir()
        supervisor.store = StateStore(supervisor.control_root)
        supervisor.backend = FakeIsolationBackend()
        supervisor.runner = subprocess.run
        supervisor.evidence = None
        supervisor.config = {"limits": {"max_phase_attempts": 3, "max_consecutive_failures": 5}}
        supervisor.git = GitManager(repo, supervisor.config)
        base = supervisor.git.current_sha()
        self.workspace = supervisor.git.create_isolated_clone(base, root / "workspace")
        self.state = BuildState(current_phase=1, phase_attempts={"1": 1}, workspace=str(self.workspace),
                                base_sha=base, phase_step="clone_completed")
        self.phase = SimpleNamespace(number=1, allowed_paths=("src/",), max_remediation_attempts=2)

    def run_failing_phase(self, outputs, code):
        gates = [GateResult(False, [{"gate": "command", "target": ["python", "tests/check.py"],
                                    "passed": False, "output": output}]) for output in outputs]
        with patch.object(self.supervisor, "_agent_operation", return_value={"status": "complete"}) as agent, \
                patch.object(self.supervisor, "_checkpoint"), \
                patch.object(self.supervisor, "_run_gate", side_effect=gates) as gate:
            with self.assertRaisesRegex(HumanEscalation, code):
                self.supervisor._run_phase(self.state, self.phase)
        self.assertEqual(gate.call_count, len(outputs))
        self.assertEqual([call.args[2] for call in agent.call_args_list],
                         ["implement", *(f"remediate-{index}" for index in range(1, len(outputs)))])
        self.assertEqual(self.state.escalation_code, code)

    def test_same_failure_stops_after_one_fix_round_and_offers_retry(self):
        output = f'  File "{self.workspace}/tests/check.py", line 21\nPermissionError'
        self.run_failing_phase([output, output], REMEDIATION_NO_PROGRESS)
        state = self.supervisor.store.load()
        self.assertIn("python tests/check.py", state.escalation_detail)
        self.assertIn("tests/check.py", state.escalation_detail)
        self.assertIn("may not be able to fix", state.escalation_detail)
        self.assertEqual(explain(state.escalation_code)["aspect"], "danger")
        self.assertTrue(grant_matches(state))
        with self.assertRaisesRegex(RuntimeError, "authorize-extra-attempt"):
            self.supervisor.retry()
        self.supervisor.retry(authorize_extra_attempt=True, nonce=state.extra_attempt_grant.nonce)
        self.assertIsNone(self.supervisor.store.load().escalation_code)

    def test_temporary_paths_and_timing_do_not_count_as_progress(self):
        self.run_failing_phase([
            "could not read /tmp/tmpabcdefgh/input.txt\nFAILED in 0.123s",
            "could not read /tmp/tmpijklmnop/input.txt\nFAILED in 0.234s",
        ], REMEDIATION_NO_PROGRESS)

    def test_changing_failures_continue_to_the_existing_limit(self):
        self.run_failing_phase([
            "could not read /tmp/tmpabcdefgh/one.txt",
            "could not read /tmp/tmpijklmnop/two.txt",
            "could not read /tmp/tmpqrstuvwx/three.txt",
        ], "REMEDIATION_ATTEMPTS_EXHAUSTED")
