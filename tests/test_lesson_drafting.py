import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from buildctl.buildctl import HumanEscalation, Supervisor, main
from buildctl.supervisor.agents import untrusted
from buildctl.supervisor.cost_report import print_costs
from buildctl.supervisor.git import GitManager
from buildctl.supervisor.isolation import (IsolationBackend, IsolationContext, IsolationError,
                                           LinuxBubblewrapBackend, MacOSSandboxBackend, conformance_record)
from buildctl.supervisor.lesson_drafting import DRAFT_PROMPT, draft_pending
from buildctl.supervisor.lesson_files import parse_lesson
from buildctl.supervisor.lesson_requests import LessonRequestStore
from buildctl.supervisor.lesson_repeats import repeat_groups
from buildctl.supervisor.phases import ConfigurationError, Phase, validate_config
from buildctl.supervisor.project_history import HistoryRef, project_identity
from buildctl.supervisor.state import StateStore
from tests.test_history_backfill import git
from tests.test_lesson_repeats import entry


class StandInSandbox(IsolationBackend):
    name = "stand-in-sandbox"

    def __init__(self, launcher):
        self.launcher = launcher
        self.calls = []

    def command(self, argv, context):
        self.calls.append((argv, context, list(context.workspace.iterdir())))
        return [sys.executable, str(self.launcher), *argv]


class LessonDraftingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.repo = self.root / "project"
        self.control = self.root / "control"
        self.control.mkdir()
        git(self.root, "init", str(self.repo))
        git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--allow-empty", "-m", "Initial commit")
        self.project, _ = project_identity(GitManager(self.repo, {}))
        self.outcome = {"title": "Check boundaries", "check": "Check empty input.",
                        "body": "Reject empty input before processing it."}
        self.claude = self.root / "claude"
        self.claude.write_text("stand-in provider")
        launcher = self.root / "launcher.py"
        self.launcher = launcher
        self.reported_cost = 1.75
        self.write_launcher()
        self.supervisor = Supervisor.__new__(Supervisor)
        supervisor = self.supervisor
        supervisor.root, supervisor.control_root = self.repo, self.control
        supervisor.git = GitManager(self.repo, {})
        supervisor.git.publish = Mock(return_value={})
        supervisor.backend = StandInSandbox(launcher)
        supervisor.config = {
            "roles": {"reviewer": {"network": True, "auth_mode": "none"}},
            "lessons": {"draft": {"command": [str(self.claude), "--model", "sonnet"], "cost_usd": 1}},
            "limits": {"max_phase_minutes": 1},
            "checkpoints": {"mvp_completion": 99},
        }
        supervisor.anchor = {"snapshot_digest": "test", "executables": {
            "lesson_draft": {"path": str(self.claude), "sha256": hashlib.sha256(self.claude.read_bytes()).hexdigest()}}}
        supervisor.dry_run = False
        supervisor.store = StateStore(self.control)
        from buildctl.supervisor.budget import BudgetLedger
        from buildctl.supervisor.usage import UsageLog

        supervisor.budget = BudgetLedger(self.control, 5)
        supervisor.usage = UsageLog(supervisor.budget)
        conformance = conformance_record(self.control, supervisor.backend, "test")
        (self.control / "isolation-conformance.json").write_text(json.dumps(conformance))
        self.store = LessonRequestStore(self.control)
        self.history = [entry(1, project=self.project), entry(2, project=self.project)]
        self.calls = supervisor.backend.calls

    def write_launcher(self):
        final_event = json.dumps({"type": "result", "result": json.dumps(self.outcome),
                                  "total_cost_usd": self.reported_cost})
        self.launcher.write_text(
            "import pathlib, sys\n"
            "assert not list(pathlib.Path.cwd().iterdir())\n"
            f"assert pathlib.Path({str(self.control / 'costs.jsonl')!r}).is_file()\n"
            f"pathlib.Path({str(self.root / 'draft-stdin')!r}).write_text(sys.stdin.read())\n"
            f"print({final_event!r})\n"
        )

    def seed_requests(self):
        self.store.add_requests(repeat_groups(self.project, self.history))

    def seed_history(self):
        ref = HistoryRef(self.repo, subprocess.run, "a" * 32)
        for item in self.history:
            ref.append(item, self.root / "history")

    def draft(self):
        with self.supervisor.store.lock():
            return draft_pending(self.supervisor, self.supervisor.store.load())

    def run_command(self):
        output = io.StringIO()
        with (patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(self.control)}),
              patch("buildctl.buildctl.Supervisor", return_value=self.supervisor),
              redirect_stdout(output), redirect_stderr(output)):
            (self.control / "trust.json").touch()
            status = main(["--repo", str(self.repo), "lessons", "draft"])
        return status, output.getvalue()

    def test_sandbox_uses_empty_read_only_workspace_and_disables_tools(self):
        self.seed_requests()
        (self.repo / "private.txt").write_text("Project file content outside the draft evidence")
        request, = self.store.read_requests().values()
        self.supervisor.config["roles"]["reviewer"]["auth_mode"] = "host_cli"
        self.assertEqual(self.draft(), 1)
        self.assertEqual(self.draft(), 0)
        history = {name: request[name] for name in ("project_id", "evidence")}
        self.assertEqual((self.root / "draft-stdin").read_text(),
                         DRAFT_PROMPT + untrusted("history", json.dumps(history, sort_keys=True)))
        [(argv, context, files)] = self.calls
        self.assertEqual(files, [])
        self.assertTrue(context.read_only_workspace)
        self.assertTrue(context.host_session)
        self.assertTrue(context.network_allowed)
        self.assertEqual(context.authoritative_repo, self.repo)
        self.assertEqual(context.control_root, self.control)
        self.assertFalse(context.workspace.is_relative_to(self.repo))
        self.assertIn("--strict-mcp-config", argv)
        for flag, value in (("--tools", ""), ("--setting-sources", "project,local"), ("--model", "sonnet")):
            self.assertEqual(argv[argv.index(flag) + 1], value)
        draft, = self.store.read_requests().values()
        lesson = parse_lesson(Path("L-0.md"), draft["draft"].encode())
        self.assertEqual(lesson.title, self.outcome["title"])
        self.assertEqual([item.phase for item in lesson.evidence], [1, 2])
        self.assertFalse((self.repo / "lessons").exists())
        self.assertEqual(len(list((self.control / "records").glob("*/*.jsonl"))), 1)

    def test_sandbox_backends_protect_project_and_empty_workspace(self):
        self.seed_requests()
        commands = []

        def inspect(argv, context):
            for backend in (MacOSSandboxBackend(), LinuxBubblewrapBackend()):
                with patch.object(backend, "available", return_value=True):
                    commands.append(backend.command(argv, context))
            return [sys.executable, str(self.launcher), *argv]

        with patch.object(self.supervisor.backend, "command", side_effect=inspect):
            self.assertEqual(self.draft(), 1)
        mac, linux = commands
        self.assertEqual(mac[0], "/usr/bin/sandbox-exec")
        self.assertIn(f'(deny file-read* file-write* (subpath "{self.repo}"))', mac[2])
        self.assertIn(f'(deny file-read* file-write* (subpath "{self.control}"))', mac[2])
        self.assertIn("--ro-bind", linux)
        self.assertNotIn(str(self.repo / ".git"), linux)
        repo_index = linux.index(str(self.repo))
        self.assertEqual(linux[repo_index - 1:repo_index + 2], ["--tmpfs", str(self.repo), "--remount-ro"])

    def test_sandbox_macos_refuses_nonempty_or_writable_drafting_workspace(self):
        workspace = self.root / "workspace"
        workspace.mkdir()
        backend = MacOSSandboxBackend()
        with patch.object(backend, "available", return_value=True):
            for host_session in (False, True):
                for read_only in (False, True):
                    with self.subTest(host_session=host_session, read_only=read_only):
                        marker = workspace / "private.txt"
                        marker.unlink(missing_ok=True)
                        if read_only:
                            marker.touch()
                        context = IsolationContext("reviewer", workspace, self.control, self.repo,
                                                   read_only_workspace=read_only, host_session=host_session,
                                                   empty_workspace=True)
                        with self.assertRaisesRegex(IsolationError, "empty read-only workspace"):
                            backend.command([str(self.claude)], context)

    def test_budget_reserves_before_launch_and_charges_reported_cost(self):
        self.seed_requests()
        self.assertEqual(self.draft(), 1)
        entries = self.supervisor.budget._entries()
        self.assertEqual([row["cost_usd"] for row in entries], [1, 0.75])
        self.assertEqual(self.supervisor.budget.spent_today(), 1.75)
        output = io.StringIO()
        with redirect_stdout(output):
            print_costs(self.control)
        self.assertIn("Lesson drafting about phase 2 | Charged $1.75", output.getvalue())

    def test_budget_skips_when_the_cap_would_be_exceeded(self):
        self.seed_requests()
        self.supervisor.budget.daily_limit = 0.5
        warning = io.StringIO()
        with redirect_stderr(warning):
            self.assertEqual(self.draft(), 0)
        self.assertIn("daily budget", warning.getvalue())
        self.assertEqual(self.calls, [])
        self.assertEqual(self.supervisor.budget.spent_today(), 0)
        self.assertNotIn("draft_status", next(iter(self.store.read_requests().values())))
        self.assertEqual(self.supervisor.store.load().history[-1]["code"], "LESSON_DRAFT_SKIPPED_BUDGET")

    def test_between_phases_detects_repeats_before_drafting(self):
        self.seed_history()
        self.assertEqual(self.store.read_requests(), {})
        phase = Mock(spec=Phase, number=2)
        next_phase = Mock(spec=Phase, number=3)

        def run_phase(state, selected):
            if selected is phase:
                self.supervisor._finish_phase(state, selected, "phase-2")
            else:
                self.assertIn("draft", next(iter(self.store.read_requests().values())))

        self.supervisor.phases = [phase, next_phase]
        with patch.object(self.supervisor, "_run_phase", side_effect=run_phase):
            self.supervisor.run()
        self.assertEqual(len(self.calls), 1)

    def test_between_phases_path_discovery_failure_allows_next_phase_and_retry(self):
        self.seed_history()
        phases = [Mock(spec=Phase, number=number) for number in (2, 3)]
        self.supervisor.phases = phases

        def finish_first(state, phase):
            if phase is phases[0]:
                self.supervisor._finish_phase(state, phase, "phase-2")

        with (patch.object(self.supervisor, "_run_phase", side_effect=finish_first) as run,
              patch("buildctl.supervisor.lesson_drafting._other_project_paths", side_effect=ValueError),
              redirect_stderr(io.StringIO())):
            self.supervisor.run()
        self.assertEqual([call.args[1] for call in run.call_args_list], phases)
        request, = self.store.read_requests().values()
        self.assertEqual(request["draft_status"], "failed")
        self.assertEqual(request["draft_detail_code"], "LESSON_DRAFT_CALL_FAILED")
        self.assertEqual(self.draft(), 0)
        status, output = self.run_command()
        self.assertEqual(status, 0, output)
        self.assertIn("Saved 1 lesson draft", output)
        self.assertEqual(self.supervisor.budget.spent_today(), 2.75)

    def test_between_phases_unhandled_drafting_error_is_audited(self):
        phase = Mock(spec=Phase, number=2)
        with (patch("buildctl.buildctl.lesson_drafting.draft_pending", side_effect=ValueError),
              redirect_stderr(io.StringIO())):
            self.supervisor._finish_phase(self.supervisor.store.load(), phase, "phase-2")
        self.assertEqual(self.supervisor.store.load().history[-1]["event"], "lesson_drafting_failed")

    def test_between_phases_mvp_checkpoint_precedes_drafting(self):
        self.supervisor.config["checkpoints"]["mvp_completion"] = 2
        phases = [Mock(spec=Phase, number=number) for number in (2, 3)]
        self.supervisor.phases = phases

        def finish_first(state, phase):
            state.phase_attempts["2"] = 1
            self.supervisor._finish_phase(state, phase, "phase-2")

        with (patch.object(self.supervisor, "_run_phase", side_effect=finish_first) as run,
              patch("buildctl.buildctl.lesson_drafting.draft_pending", side_effect=ValueError) as drafting):
            with self.assertRaisesRegex(HumanEscalation, "CHECKPOINT_REQUIRED"):
                self.supervisor.run()
            self.assertEqual(self.supervisor.store.load().pending_approval.checkpoint, "mvp_completion")
            with self.assertRaises(RuntimeError):
                self.supervisor.run()
        self.assertEqual(run.call_count, 1)
        drafting.assert_not_called()

    def test_on_demand_retries_an_interrupted_call_with_a_new_reservation(self):
        self.seed_requests()
        with patch("buildctl.supervisor.lesson_drafting._launch", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.draft()
        operation, = self.supervisor.store.load().operations.values()
        self.assertEqual(operation.status, "started")
        self.assertEqual(self.draft(), 0)
        status, output = self.run_command()
        self.assertEqual(status, 0, output)
        operations = self.supervisor.store.load().operations
        self.assertEqual(operations[operation.id].detail_code, "LESSON_DRAFT_RETRIED_UNKNOWN")
        self.assertEqual({op.status for op in operations.values()}, {"failed", "completed"})
        self.assertEqual(self.supervisor.budget.spent_today(), 2.75)

    def test_on_demand_detects_repeats_before_drafting(self):
        self.seed_history()
        self.assertEqual(self.store.read_requests(), {})
        status, output = self.run_command()
        self.assertEqual(status, 0, output)
        self.assertIn("Saved 1 lesson draft", output)
        self.assertIn("draft", next(iter(self.store.read_requests().values())))

    def test_on_demand_refuses_while_build_holds_the_lock(self):
        self.seed_history()
        with self.supervisor.store.lock():
            status, output = self.run_command()
        self.assertEqual(status, 2)
        self.assertIn("lock", output)
        self.assertEqual(self.store.read_requests(), {})
        self.assertEqual(self.calls, [])

    def test_malformed_draft_is_discarded_with_warning(self):
        self.seed_requests()
        self.outcome = {"title": "Incomplete"}
        self.write_launcher()
        warning = io.StringIO()
        with redirect_stderr(warning):
            self.assertEqual(self.draft(), 0)
        self.assertIn("malformed", warning.getvalue())
        request, = self.store.read_requests().values()
        self.assertNotIn("draft", request)
        self.assertEqual(request["draft_status"], "discarded")
        self.assertEqual(request["draft_detail_code"], "LESSON_DRAFT_MALFORMED")
        status, output = self.run_command()
        self.assertEqual(status, 0, output)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.supervisor.budget.spent_today(), 1.75)

    def test_config_rejects_extra_arguments(self):
        for flag in ("--mcp-config", "--settings", "--add-dir", "--plugin-dir", "--permission-mode",
                     "--tools", "--model=sonnet", "-p"):
            with self.subTest(flag=flag), self.assertRaisesRegex(ConfigurationError, "optional --model"):
                self.supervisor.config["lessons"]["draft"]["command"] = [str(self.claude), flag, "value"]
                validate_config(self.supervisor.config, self.repo)

    def test_off_without_config_leaves_history_and_budget_untouched(self):
        self.seed_history()
        del self.supervisor.config["lessons"]["draft"]
        self.assertEqual(self.draft(), 0)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.store.folder.exists())
        self.assertFalse(self.supervisor.budget.path.exists())
