from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from buildctl.supervisor.gates import MechanicalGates
from buildctl.supervisor.heartbeat import Heartbeat
from buildctl.supervisor.inspect import read_heartbeat
from buildctl.supervisor.isolation import FakeIsolationBackend


RUN = """
import sys
from pathlib import Path
from types import SimpleNamespace

from buildctl.buildctl import Supervisor
from buildctl.supervisor import heartbeat
from buildctl.supervisor.state import StateStore

heartbeat.INTERVAL_SECONDS = 0.05
supervisor = Supervisor.__new__(Supervisor)
supervisor.control_root = Path(sys.argv[1])
supervisor.store = StateStore(supervisor.control_root)
supervisor.dry_run = False
supervisor.phases = [SimpleNamespace(number=6)]

def block(state, phase):
    supervisor._heartbeat_step(phase.number, "gate-1")
    sys.stdin.readline()

supervisor._run_phase = block
supervisor.run()
"""


class HeartbeatTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        self.path = self.root / "heartbeat.json"

    def write_heartbeat(self, *, age=0, step_age=0, pid=None):
        self.path.write_text(json.dumps({
            "at": (self.now - timedelta(seconds=age)).isoformat(),
            "pid": os.getpid() if pid is None else pid, "phase": 6, "step": "implement",
            "step_started_at": (self.now - timedelta(seconds=max(age, step_age))).isoformat(),
        }))

    def test_read_states(self):
        self.assertEqual(read_heartbeat(self.root, now=self.now)["status"], "absent")
        for age, step_age, expected in (
            (14, 300, "working"), (0, 301, "quiet"), (15, 15, "stopped_responding"),
        ):
            with self.subTest(age=age, step_age=step_age):
                self.write_heartbeat(age=age, step_age=step_age)
                result = read_heartbeat(self.root, now=self.now)
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["step_started_at"],
                                 (self.now - timedelta(seconds=step_age)).isoformat())
        self.path.write_text("[]")
        self.assertEqual(read_heartbeat(self.root, now=self.now)["status"], "stopped_responding")

    def test_recorded_output_resets_quiet_clock(self):
        self.write_heartbeat(step_age=600)
        output = (self.now - timedelta(seconds=10)).isoformat()
        with patch("buildctl.supervisor.inspect.last_output_at", return_value=output):
            self.assertEqual(read_heartbeat(self.root, now=self.now)["status"], "quiet")
            result = read_heartbeat(self.root, now=self.now, recording=True)
        self.assertEqual(result["status"], "working")
        self.assertEqual(result["last_activity_at"], output)

    def test_gate_capture_reports_output_and_preserves_streams(self):
        with patch("buildctl.supervisor.heartbeat.INTERVAL_SECONDS", 0.05), Heartbeat(self.root, 6) as heartbeat:
            gates = MechanicalGates(self.root, self.root, self.root, FakeIsolationBackend(),
                                    watch_output=heartbeat.watch_output)
            heartbeat.step(6, "gate-1")
            result = gates._capture_command(
                [sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr)"],
                self.root, self.root, 5, os.environ.copy())
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "out\n", "err\n"))
            data = self.wait_for_output()
        quiet_at = datetime.fromisoformat(data["gate_output_at"]) + timedelta(seconds=301)
        data["at"] = quiet_at.isoformat()
        self.path.write_text(json.dumps(data))
        result = read_heartbeat(self.root, now=quiet_at)
        self.assertEqual(result["status"], "quiet")
        self.assertEqual(result["last_activity_at"], data["gate_output_at"])

    def wait_for_output(self):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            data = json.loads(self.path.read_text())
            if data["gate_output_at"]:
                return data
            time.sleep(0.01)
        self.fail("The heartbeat did not report gate output")

    def start_supervisor(self):
        process = subprocess.Popen([sys.executable, "-B", "-c", RUN, str(self.root)],
                                   stdin=subprocess.PIPE)
        self.addCleanup(self.stop_supervisor, process)
        return process

    @staticmethod
    def stop_supervisor(process):
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdin.close()

    def wait_for_heartbeat(self, process, after=None):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and process.poll() is None:
            try:
                data = json.loads(self.path.read_text())
            except FileNotFoundError:
                time.sleep(0.01)
                continue
            if data["step"] == "gate-1" and data["at"] != after:
                return data
            time.sleep(0.01)
        self.fail(f"Supervisor did not write the expected heartbeat. Exit code: {process.poll()}")

    def test_run_refreshes_without_changes_to_state_or_audit_and_cleans_up(self):
        process = self.start_supervisor()
        first = self.wait_for_heartbeat(process)
        self.assertEqual(first["pid"], process.pid)
        self.assertEqual(first["phase"], 6)
        self.assertEqual(read_heartbeat(self.root)["status"], "working")
        audited = [self.root / name for name in ("state.json", "audit.jsonl")]
        before = [path.read_bytes() for path in audited]
        second = self.wait_for_heartbeat(process, after=first["at"])
        self.assertEqual(second["step_started_at"], first["step_started_at"])
        self.assertEqual([path.read_bytes() for path in audited], before)
        process.stdin.close()
        self.assertEqual(process.wait(timeout=5), 0)
        self.assertEqual(read_heartbeat(self.root)["status"], "absent")

    def test_kill_leaves_heartbeat_and_stops_refreshing(self):
        process = self.start_supervisor()
        self.wait_for_heartbeat(process)
        process.kill()
        process.wait(timeout=5)
        left = json.loads(self.path.read_text())
        written = datetime.fromisoformat(left["at"])
        self.assertEqual(read_heartbeat(self.root, now=written)["status"], "stopped_responding")
        self.assertEqual(read_heartbeat(self.root, now=written + timedelta(seconds=16))["status"],
                         "stopped_responding")
        self.assertEqual(json.loads(self.path.read_text()), left)
