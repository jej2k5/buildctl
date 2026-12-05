import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from buildctl.buildctl import HumanEscalation, Supervisor
from buildctl.supervisor.agents import AgentError, RoleRunner
from buildctl.supervisor.gates import MechanicalGates
from buildctl.supervisor.isolation import (FakeIsolationBackend, IsolationContext, LinuxBubblewrapBackend,
                                           MacOSSandboxBackend, RoleTempError, role_temp_dir,
                                           sanitized_environment)
from buildctl.supervisor.state import Operation


PAYLOAD = """
import json, os, sys, tempfile
from pathlib import Path

path = Path(tempfile.gettempdir()).resolve()
assert all(Path(os.environ[key]) == path for key in ('TMPDIR', 'TMP', 'TEMP'))
assert not path.is_relative_to(Path.cwd().resolve())
assert not path.is_relative_to(Path(sys.argv[1]))
(path / 'left-for-cleanup').write_text('writable')
print(json.dumps(dict(temp=str(path))))
sys.exit(int(sys.argv[2]))
"""


class RoleTempTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        workspace, control, repo = (root / name for name in ("workspace", "control", "repo"))
        (workspace / ".git").mkdir(parents=True)
        control.mkdir()
        repo.mkdir()
        self.context = IsolationContext("implementer", workspace, control, repo)
        self.backend = FakeIsolationBackend()

    def argv(self, exit_code=0):
        return [sys.executable, "-c", PAYLOAD, str(self.context.authoritative_repo), str(exit_code)]

    def agent(self, role, auth_mode="none", runner=subprocess.run, exit_code=0):
        config = {"roles": {role: {"command": self.argv(exit_code), "auth_mode": auth_mode}}}
        return RoleRunner(config, self.backend, self.context, runner=runner)

    def gate(self, runner):
        return MechanicalGates(self.context.workspace, self.context.control_root,
                               self.context.authoritative_repo, self.backend, runner=runner)

    def test_gate_and_agent_temp_folder_lifecycle(self):
        folders = []

        def capture(*args, **kwargs):
            path = Path(kwargs["env"]["TMPDIR"])
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
            folders.append(path)
            return subprocess.run(*args, **kwargs)

        for role, auth_mode, debate in (
            ("implementer", "none", False), ("reviewer", "none", False),
            ("documenter", "none", False), ("arbiter", "none", False),
            ("reviewer", "host_cli", False), ("implementer", "none", True),
            ("reviewer", "none", True),
        ):
            with self.subTest(role=role, auth_mode=auth_mode, debate=debate):
                output = self.context.control_root / f"result-{len(folders)}"
                self.agent(role, auth_mode, capture).run(role, "prompt", output, 10, debate=debate)
                self.assertFalse(folders[-1].exists())
        output = self.context.control_root / "failure"
        with self.assertRaisesRegex(AgentError, "IMPLEMENTER_PROCESS_FAILED"):
            self.agent("implementer", runner=capture, exit_code=1).run("implementer", "prompt", output, 10)
        self.assertFalse(folders[-1].exists())
        phase = SimpleNamespace(required_files=[], commands=[self.argv(), self.argv(1)])
        results = self.gate(capture).run(phase, 10).details
        self.assertEqual([item["passed"] for item in results], [True, False], results)
        self.assertFalse(folders[-1].exists())
        self.assertFalse(folders[-2].exists())
        self.assertEqual(len(set(folders)), len(folders))

    def test_unwritable_temp_folder_stops_both_launch_paths(self):
        runner = Mock()
        folders = []

        def refuse(*, dir):
            folders.append(dir)
            raise PermissionError()

        with patch("buildctl.supervisor.isolation.tempfile.TemporaryFile", side_effect=refuse):
            with self.assertRaisesRegex(AgentError, r"Cannot write to .*buildctl-role-"):
                self.agent("implementer", runner=runner).run(
                    "implementer", "prompt", self.context.control_root / "result", 10)
            phase = SimpleNamespace(required_files=[], commands=[self.argv()])
            with self.assertRaisesRegex(RoleTempError, r"Cannot write to .*buildctl-role-"):
                self.gate(runner).run(phase, 10)
        runner.assert_not_called()
        self.assertEqual(len(folders), 2)
        self.assertTrue(all(not path.exists() for path in folders))

    def test_invalid_temp_location_has_no_fallback(self):
        for parent in (self.context.workspace, self.context.authoritative_repo,
                       self.context.control_root / "missing"):
            with self.subTest(parent=parent), patch.dict(os.environ, {"TMPDIR": str(parent)}):
                with self.assertRaisesRegex(RoleTempError, re.escape(str(parent))):
                    with role_temp_dir(self.context):
                        self.fail("A protected or missing temp location was accepted")

    def test_supervisor_closes_a_gate_operation_that_cannot_start(self):
        supervisor = Supervisor.__new__(Supervisor)
        supervisor.store = Mock()
        supervisor._remaining_seconds = Mock(return_value=10)
        supervisor._escalate = Mock(side_effect=HumanEscalation("AGENT_OPERATION_FAILED"))
        operation = Operation("gate-1", "gate", 14, status="started")
        runner = Mock()
        phase = SimpleNamespace(required_files=[], commands=[self.argv()])
        with patch.dict(os.environ, {"TMPDIR": str(self.context.workspace)}):
            with self.assertRaises(HumanEscalation):
                supervisor._run_gate(object(), phase, self.gate(runner), operation)
        runner.assert_not_called()
        self.assertEqual(operation.status, "failed")
        self.assertEqual(operation.detail_code, "GATE_TEMP_FOLDER_FAILED")
        self.assertIn(str(self.context.workspace), supervisor._escalate.call_args.args[2])

    def test_environment_overrides_credentials_without_needing_a_home(self):
        with role_temp_dir(self.context) as context:
            legacy = dict.fromkeys(("TMPDIR", "TMP", "TEMP"), "other")
            env = sanitized_environment("implementer", legacy, temp_dir=context.temp_dir)
            self.assertNotIn("HOME", env)
            for key in legacy:
                self.assertEqual(env[key], str(context.temp_dir))

    def test_backends_add_only_the_role_temp_folder_to_writable_paths(self):
        output = self.context.workspace / ".factory-runtime" / "output"
        output.mkdir(parents=True)
        base = replace(self.context, output_dir=output, host_home=output / "host",
                       read_only_workspace=True, network_allowed=True)
        with role_temp_dir(base) as context:
            path = str(context.temp_dir)
            for host_session in (False, True):
                backend = MacOSSandboxBackend()
                original = replace(base, host_session=host_session)
                updated = replace(context, host_session=host_session)
                with patch.object(backend, "available", return_value=True):
                    original_profile = backend.command(["/bin/true"], original)[2]
                    profile = backend.command(["/bin/true"], updated)[2]
                self.assertEqual(profile.replace(f' (allow file-write* (subpath {json.dumps(path)}))', ""),
                                 original_profile)
            backend = LinuxBubblewrapBackend()
            with patch.object(backend, "available", return_value=True):
                original_command = backend.command(["/bin/true"], base)
                command = backend.command(["/bin/true"], context)
            index = command.index(path) - 1
            self.assertEqual(command[index:index + 3], ["--bind", path, path])
            self.assertEqual(command[:index] + command[index + 3:], original_command)

    @unittest.skipIf(os.environ.get("BUILDCTL_TESTS_IN_GATE") == "1", "real sandboxes cannot run inside the gate")
    def test_tempfile_inside_production_sandbox(self):
        self.backend = MacOSSandboxBackend()
        if not self.backend.available():
            self.backend = LinuxBubblewrapBackend()
        if not self.backend.available():
            self.skipTest("no production sandbox backend is installed")
        self.backend.preflight()
        self.backend.prepare(self.context.control_root)
        calls = [("implementer", "none", False), ("reviewer", "none", False),
                 ("documenter", "none", False), ("arbiter", "none", False),
                 ("implementer", "none", True), ("reviewer", "none", True)]
        if isinstance(self.backend, MacOSSandboxBackend):
            calls.append(("reviewer", "host_cli", False))
        for index, (role, auth_mode, debate) in enumerate(calls):
            with self.subTest(role=role, auth_mode=auth_mode, debate=debate):
                output = self.context.control_root / f"result-{index}"
                result = self.agent(role, auth_mode).run(role, "prompt", output, 15, debate=debate)
                self.assertFalse(Path(result["temp"]).exists())
        phase = SimpleNamespace(required_files=[], commands=[self.argv()])
        result = self.gate(subprocess.run).run(phase, 15)
        self.assertTrue(result.passed, result.details)
        self.assertFalse(Path(json.loads(result.details[0]["output"])["temp"]).exists())
