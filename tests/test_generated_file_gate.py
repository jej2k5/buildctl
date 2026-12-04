import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from buildctl.buildctl import HumanEscalation, Supervisor
from buildctl.supervisor.gates import MechanicalGates
from buildctl.supervisor.git import GitManager, GitSafetyError
from buildctl.supervisor.isolation import FakeIsolationBackend
from buildctl.supervisor.state import BuildState, StateStore


class RecordingBackend(FakeIsolationBackend):
    def command(self, argv, context):
        if context.source_workspace is not None:
            self.context = context
        return super().command(argv, context)


class GeneratedFileGateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.workspace, self.control, self.repo = (root / name for name in ("work", "control", "repo"))
        for path in (self.workspace, self.control, self.repo):
            path.mkdir()
        self.git = GitManager(self.repo, {})
        self.git._git("init", "-q")
        self.base = {"output.txt": b"base\n", "other.txt": b"other base\n"}
        for name, data in self.base.items():
            (self.workspace / name).write_bytes(data)
            (self.repo / name).write_bytes(data)
        self.git._git("add", ".")
        self.git._git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "base")
        self.baseline = self.git.manifest(self.workspace)
        self.output = self.workspace / "output.txt"
        self.output.write_bytes(b"rebuilt\n")
        self.command = [sys.executable, "generate.py"]
        self.entries = [{"path": "output.txt", "command": self.command}]
        self.phase = SimpleNamespace(number=1, required_files=(), commands=((sys.executable, "-V"),))
        self.backend = RecordingBackend()
        self.state = BuildState(phase_attempts={"1": 1}, base_sha=self.git.current_sha(),
                                deadline_at=(datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat())
        self.supervisor = Supervisor.__new__(Supervisor)
        self.supervisor.config = {"limits": {"max_consecutive_failures": 5}}
        self.supervisor.store = StateStore(self.control)
        self.artifact = self.control / "GATE_RESULT.json"

    def run_gate(self, script, allowed=("output.txt", "other.txt")):
        (self.workspace / "generate.py").write_text("from pathlib import Path\n" + script)
        runner = MechanicalGates(self.workspace, self.control, self.repo, self.backend,
                                 generated_entries=self.entries, baseline=self.baseline,
                                 allowed_paths=allowed,
                                 read_base=lambda path: self.git.base_file(self.state.base_sha, path))
        result = self.supervisor._gate_operation(self.state, self.phase, runner, self.artifact)
        self.supervisor._stop_on_generated_failure(self.state, result)
        return result

    def test_match_records_digests(self):
        result = self.run_gate("Path('output.txt').write_text('rebuilt\\n')")
        self.assertTrue(result["passed"])
        recorded = next(item for item in json.loads(self.artifact.read_text())["details"]
                        if item["gate"] == "generated_file")
        digest = hashlib.sha256(self.output.read_bytes()).hexdigest()
        self.assertEqual(recorded["command"], self.command)
        self.assertEqual(recorded["agent_digest"], digest)
        self.assertEqual(recorded["rebuilt_digest"], digest)
        self.assertFalse(self.backend.context.network_allowed)
        self.assertEqual(self.backend.context.role, "gate")
        self.assertEqual(self.backend.context.source_workspace, self.workspace)
        self.assertFalse(self.backend.context.workspace.exists())

    def assert_generated_stop(self, script, detail):
        with self.assertRaisesRegex(HumanEscalation, "GENERATED_FILE_MISMATCH"):
            self.run_gate(script)
        self.assertIn("output.txt", self.state.escalation_detail)
        self.assertIn(detail, self.state.escalation_detail)
        self.assertFalse(json.loads(self.artifact.read_text())["passed"])

    def test_hand_edit_stops_with_first_difference(self):
        self.output.write_bytes(b"hand edit\n")
        self.assert_generated_stop("Path('output.txt').write_text('rebuilt\\n')", "Agent: 'hand edit")

    def test_failed_command_stops(self):
        self.assert_generated_stop("raise SystemExit('generator failed')", "generator failed")

    def test_missing_write_stops_even_when_another_command_writes_the_path(self):
        self.entries.insert(0, {"path": "other.txt", "command": [
            sys.executable, "-c", "from pathlib import Path; "
            "Path('other.txt').write_text('new'); Path('output.txt').write_text('rebuilt\\n')"]})
        (self.workspace / "other.txt").write_text("new")
        self.assert_generated_stop("pass", "did not write")

    def test_rebuild_reads_base_versions_of_all_generated_paths(self):
        self.entries.append({"path": "other.txt", "command": [
            sys.executable, "-c", "from pathlib import Path; Path('other.txt').write_text('new')"]})
        (self.workspace / "other.txt").write_text("new")
        result = self.run_gate(
            "assert Path('output.txt').read_bytes() == b'base\\n'\n"
            "assert Path('other.txt').read_bytes() == b'other base\\n'\n"
            "Path('output.txt').write_text('rebuilt\\n')")
        self.assertTrue(result["passed"])

    def test_undeclared_file_is_untouched_and_unchanged_entry_is_skipped(self):
        self.entries.append({"path": "other.txt", "command": [sys.executable, "-c", "raise SystemExit(1)"]})
        undeclared = self.workspace / "local.txt"
        undeclared.write_text("agent input")
        result = self.run_gate(
            "assert Path('local.txt').read_text() == 'agent input'\n"
            "Path('local.txt').write_text('scratch change')\n"
            "Path('output.txt').write_text('rebuilt\\n')")
        self.assertTrue(result["passed"])
        self.assertEqual(undeclared.read_text(), "agent input")
        self.assertEqual([item["target"] for item in result["details"] if item["gate"] == "generated_file"],
                         ["output.txt"])

    def test_acceptance_cannot_replace_the_checked_output(self):
        self.phase.commands = ((sys.executable, "-c",
                                "from pathlib import Path; Path('output.txt').write_text('changed')"),)
        self.assert_generated_stop("Path('output.txt').write_text('rebuilt\\n')",
                                   "acceptance commands changed the file")

    def test_out_of_scope_output_is_refused(self):
        with self.assertRaisesRegex(GitSafetyError, "unattributed path: output.txt"):
            self.run_gate("raise AssertionError('must not run')", allowed=("generate.py",))
