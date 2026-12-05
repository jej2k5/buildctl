"""A check the sandbox couldn't start stops the phase instead of paying for fix rounds.

In the third splitbill run on 0.4.0, every check died with "sandbox-exec: execvp() of
'.../bin/python' failed: Operation not permitted". The code never ran, but buildctl sent each
failure to the implementer as broken tests and paid for fix rounds until the limit ($8).
Gate commands come from build.yaml, not from the agent, so no code change could have helped.
"""
import os
import platform
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from buildctl.buildctl import GATE_ENVIRONMENT_FAILURE, HumanEscalation, Supervisor
from buildctl.supervisor.gates import MechanicalGates
from buildctl.supervisor.inspect import ESCALATIONS as INSPECT_WORDS
from buildctl.supervisor.isolation import (FakeIsolationBackend, LinuxBubblewrapBackend,
                                           MacOSSandboxBackend)
from buildctl.supervisor.state import BuildState, StateStore

MAC_EXEC = "sandbox-exec: execvp() of '/Users/op/.local/share/uv/python/bin/python3' failed: Operation not permitted"
BWRAP_EXEC = "bwrap: execvp /home/op/.local/bin/python3: No such file or directory"


class LaunchFailureTests(unittest.TestCase):
    def test_macos_names_its_own_exec_failure(self):
        self.assertEqual(MacOSSandboxBackend().launch_failure(71, MAC_EXEC + "\n"), MAC_EXEC)

    def test_macos_ignores_a_check_that_merely_fails(self):
        backend = MacOSSandboxBackend()
        self.assertIsNone(backend.launch_failure(1, "FAILED (failures=1)"))
        self.assertIsNone(backend.launch_failure(71, "some test exited 71"))
        self.assertIsNone(backend.launch_failure(0, MAC_EXEC))

    def test_linux_names_its_own_exec_failure(self):
        self.assertEqual(LinuxBubblewrapBackend().launch_failure(1, BWRAP_EXEC), BWRAP_EXEC)
        self.assertIsNone(LinuxBubblewrapBackend().launch_failure(1, "AssertionError: bwrap: x"))
        self.assertIsNone(LinuxBubblewrapBackend().launch_failure(0, BWRAP_EXEC))

    def test_the_test_backend_never_claims_one(self):
        self.assertIsNone(FakeIsolationBackend().launch_failure(71, MAC_EXEC))


class MacLaunchBackend(FakeIsolationBackend):
    launch_failure = MacOSSandboxBackend.launch_failure


class GateStopsOnLaunchFailureTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.workspace, self.control, self.repo = (root / name for name in ("work", "control", "repo"))
        for path in (self.workspace, self.control, self.repo):
            path.mkdir()
        self.phase = SimpleNamespace(number=1, required_files=(), commands=(("/opt/tool/python3", "-V"),))
        self.state = BuildState(phase_attempts={"1": 1},
                                deadline_at=(datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat())
        self.supervisor = Supervisor.__new__(Supervisor)
        self.supervisor.config = {"limits": {"max_consecutive_failures": 5}}
        self.supervisor.store = StateStore(self.control)

    def gate(self, returncode, stderr):
        def runner(command, **kwargs):
            return SimpleNamespace(returncode=returncode, stdout="", stderr=stderr)
        gates = MechanicalGates(self.workspace, self.control, self.repo, MacLaunchBackend(), runner)
        return self.supervisor._gate_operation(self.state, self.phase, gates, self.control / "GATE_RESULT.json")

    def test_a_launch_failure_stops_the_phase_with_the_sandbox_message(self):
        result = self.gate(71, MAC_EXEC)
        self.assertFalse(result["passed"])
        detail = [item for item in result["details"] if item["gate"] == "command"][0]
        self.assertTrue(detail["environment"])
        self.assertIn("never ran", detail["output"])
        with self.assertRaisesRegex(HumanEscalation, GATE_ENVIRONMENT_FAILURE):
            self.supervisor._stop_on_gate_environment_failure(self.state, result)
        self.assertEqual(self.state.escalation_code, GATE_ENVIRONMENT_FAILURE)
        self.assertIn("Operation not permitted", self.state.escalation_detail)
        self.assertIn("/opt/tool/python3", self.state.escalation_detail)

    def test_a_failing_test_still_goes_to_a_fix_round(self):
        result = self.gate(1, "FAILED (failures=1)")
        self.assertFalse(result["passed"])
        self.assertNotIn("environment", result["details"][0])
        self.supervisor._stop_on_gate_environment_failure(self.state, result)
        self.assertIsNone(self.state.escalation_code)

    def test_the_stop_has_plain_words(self):
        self.assertIn(GATE_ENVIRONMENT_FAILURE, INSPECT_WORDS)
        manual = (Path(__file__).resolve().parents[1] / "docs" / "06-stops.md").read_text()
        self.assertIn(f"#### {GATE_ENVIRONMENT_FAILURE} {{#{GATE_ENVIRONMENT_FAILURE}", manual)


@unittest.skipIf(os.environ.get("BUILDCTL_TESTS_IN_GATE") == "1",
                 "starts its own sandbox, which cannot run inside the gate's")
@unittest.skipUnless(platform.system() == "Darwin" and Path("/usr/bin/sandbox-exec").is_file(),
                     "macOS sandbox not available")
class RealSandboxExecTests(unittest.TestCase):
    def test_the_real_message_is_recognised(self):
        completed = subprocess.run(["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)",
                                    "/nonexistent/buildctl-probe"], capture_output=True, text=True)
        self.assertIsNotNone(MacOSSandboxBackend().launch_failure(completed.returncode, completed.stderr))


if __name__ == "__main__":
    unittest.main()
