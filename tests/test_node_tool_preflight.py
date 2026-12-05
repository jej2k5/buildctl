import unittest
from pathlib import Path
from unittest import mock

from buildctl.buildctl import GATE_ENVIRONMENT_FAILURE, HumanEscalation
from buildctl.supervisor import gates
from buildctl.supervisor.isolation import IsolationError

from tests import test_generated_review
from tests.test_hidden_python import supervisor


class NodeToolPreflightTests(unittest.TestCase):
    def test_missing_and_hidden_tools_refuse_both_entry_points(self):
        for name in ("node", "npm", "npx"):
            token = "{" + name + "}"
            hidden = str(Path.home() / "bin" / name)
            for path in (None, hidden):
                for generated in (False, True):
                    with self.subTest(name=name, path=path, generated=generated):
                        command = [token, "--version"]
                        value = supervisor([] if generated else [command],
                                           [{"path": "out", "command": command}] if generated else [])
                        with mock.patch.object(gates.shutil, "which",
                                               side_effect=lambda tool: path if tool == name else f"/opt/node/{tool}"):
                            for method, error in ((value.bootstrap, RuntimeError),
                                                  (value.verify_isolation, IsolationError)):
                                with self.assertRaises(error) as caught:
                                    method()
                                self.assertIn(name, str(caught.exception))
                                self.assertIn(path or "PATH", str(caught.exception))

    def test_no_node_placeholder_does_not_check_path(self):
        value = supervisor([["/usr/bin/true"]])
        with mock.patch.object(gates.shutil, "which") as which:
            self.assertIsNone(value._gate_tool_problem())
            which.assert_not_called()


class ProvisioningStopTests(unittest.TestCase):
    def test_phase_spends_a_fix_round_only_for_the_bad_lockfile(self):
        for hidden in (True, False):
            with self.subTest(hidden=hidden):
                fixture = test_generated_review.GeneratedReviewTests()
                self.addCleanup(fixture.doCleanups)
                fixture.setUp()
                fixture.config["generated"] = []
                fixture.phase.commands = (("{node}", "--version"),)
                fixture.phase.max_remediation_attempts = 1
                (fixture.workspace / "package.json").write_text("{}")
                (fixture.workspace / "package-lock.json").write_text("invalid JSON")
                folder = Path.home() / "bin" if hidden else Path("/opt/node")
                calls = []

                def agent_operation(state, phase, kind, paid, output, run, **kwargs):
                    calls.append(kind)
                    return {"status": "complete"}

                code = GATE_ENVIRONMENT_FAILURE if hidden else "REMEDIATION_ATTEMPTS_EXHAUSTED"
                with (mock.patch.object(gates.shutil, "which", side_effect=lambda name: str(folder / name)),
                      mock.patch.object(fixture.supervisor, "_agent_operation", side_effect=agent_operation),
                      self.assertRaisesRegex(HumanEscalation, code)):
                    fixture.supervisor._run_phase(fixture.state, fixture.phase)
                self.assertEqual(calls, ["implement"] if hidden else ["implement", "remediate-1"])
                if hidden:
                    self.assertIn("package-lock.json\n", fixture.state.escalation_detail)

    def test_generated_check_launch_failure_stops_before_review(self):
        fixture = test_generated_review.GeneratedReviewTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.supervisor.runner = mock.Mock(side_effect=FileNotFoundError("sandbox missing"))
        with self.assertRaisesRegex(HumanEscalation, GATE_ENVIRONMENT_FAILURE):
            fixture.run_phase(None)
        self.assertEqual(fixture.review_calls, 0)
        self.assertIn("output.txt", fixture.state.escalation_detail)
