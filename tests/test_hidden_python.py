"""buildctl refuses to start when its own Python sits where the gate sandbox can't run it.

The 0.4.0 demo rerun ran buildctl on uv's managed Python inside the home folder. A product
environment is a virtual environment whose python links back to that interpreter, and both
gate sandboxes hide the home folder, so every {python} check died with "Operation not
permitted". buildctl read those as failed checks and paid for four rounds of fixes that could
never pass. It now refuses before any paid call, and the isolation check refuses too.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from buildctl.buildctl import Supervisor
from buildctl.supervisor import gates
from buildctl.supervisor.gates import PRODUCT_MANIFEST, MechanicalGates, hidden_python_problem
from buildctl.supervisor.isolation import FakeIsolationBackend, IsolationError

HIDDEN = Path.home().resolve() / ".local/share/uv/python/cpython-3.12/bin/python3.12"
VISIBLE = Path("/opt/homebrew/bin/python3.13")


def phase_with(*commands):
    return SimpleNamespace(number=1, commands=tuple(tuple(argv) for argv in commands))


def supervisor(commands, generated=()):
    value = Supervisor.__new__(Supervisor)
    value.dry_run = False
    value.phases = [phase_with(*commands)]
    value.config = {"generated": list(generated)}
    return value


class HiddenPythonWordsTests(unittest.TestCase):
    def test_a_python_under_home_is_named_with_the_fix(self):
        words = hidden_python_problem(HIDDEN)
        self.assertIn(str(HIDDEN), words)
        self.assertIn("home folder", words)
        self.assertIn("uv tool install --force --python", words)

    def test_a_python_outside_home_is_fine(self):
        self.assertIsNone(hidden_python_problem(VISIBLE))


class GateRefusesHiddenPythonTests(unittest.TestCase):
    def test_no_environment_is_built_and_no_check_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            workspace, control, repo = root / "ws", root / "ctl", root / "repo"
            for path in (workspace, control, repo):
                path.mkdir()
            (workspace / PRODUCT_MANIFEST).write_text('[project]\nname = "p"\nversion = "0"\n')
            calls = []

            def runner(command, **kwargs):
                calls.append(list(command))
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            gate = MechanicalGates(workspace, control, repo, FakeIsolationBackend(), runner)
            with mock.patch.object(gates, "product_python", return_value=HIDDEN):
                result = gate.run(SimpleNamespace(required_files=[], commands=[["{python}", "-V"]]), 30)
        self.assertFalse(result.passed)
        provision = [d for d in result.details if d["gate"] == "dependency_provision"][0]
        self.assertIn("home folder", provision["output"])
        self.assertEqual(calls, [])


class SupervisorRefusesHiddenPythonTests(unittest.TestCase):
    def test_run_refuses_before_any_paid_call(self):
        """`buildctl run` and `buildctl phase` both bootstrap before the first phase."""
        value = supervisor([["{python}", "-m", "pytest"]])
        with mock.patch.object(gates, "product_python", return_value=HIDDEN):
            with self.assertRaisesRegex(RuntimeError, "can't run: .*home folder"):
                value.bootstrap()

    def test_isolation_verify_refuses(self):
        value = supervisor([["{python}", "-m", "pytest"]])
        with mock.patch.object(gates, "product_python", return_value=HIDDEN):
            with self.assertRaisesRegex(IsolationError, "home folder"):
                value.verify_isolation()

    def test_generated_file_commands_count(self):
        value = supervisor([["npm", "test"]], generated=[{"path": "x", "command": ["{python}", "gen.py"]}])
        with mock.patch.object(gates, "product_python", return_value=HIDDEN):
            self.assertIsNotNone(value._hidden_python_problem())

    def test_a_project_without_python_checks_is_not_refused(self):
        value = supervisor([["/usr/bin/true"]])
        with mock.patch.object(gates, "product_python", return_value=HIDDEN):
            self.assertIsNone(value._hidden_python_problem())

    def test_a_visible_python_is_not_refused(self):
        value = supervisor([["{python}", "-m", "pytest"]])
        with mock.patch.object(gates, "product_python", return_value=VISIBLE):
            self.assertIsNone(value._hidden_python_problem())


if __name__ == "__main__":
    unittest.main()
