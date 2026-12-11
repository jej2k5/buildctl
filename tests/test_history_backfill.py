import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from buildctl.buildctl import control_root_for, main
from buildctl.supervisor.git import GitManager, GitSafetyError
from buildctl.supervisor.history_fetch import HISTORY_REMOTE_PREFIX, fetch_history
from buildctl.supervisor.project_history import HISTORY_PREFIX, HistoryRef, machine_identity, make_entry, project_identity
from buildctl.supervisor.state import BuildState, Operation, StateStore


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


class HistoryBackfillTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.repo = self.root / "project"
        self.remote = self.root / "remote.git"
        git(self.root, "init", "--bare", str(self.remote))
        git(self.root, "init", "-b", "main", str(self.repo))
        git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--allow-empty", "-m", "Initial commit")
        git(self.repo, "remote", "add", "origin", str(self.remote))
        env = dict(os.environ, XDG_STATE_HOME=str(self.root / "state"), BUILDCTL_MACHINE_LABEL="Local machine")
        env.pop("BUILDCTL_STATE_DIR", None)
        patcher = patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.control = control_root_for(self.repo)
        self.machine = machine_identity(self.control.parent)
        self.other = "a" * 32
        self.project, _ = project_identity(GitManager(self.repo, {}))

    def command(self, command, expected=0):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            result = main(["--repo", str(self.repo), "lessons", command])
        self.assertEqual(result, expected, out.getvalue())
        return out.getvalue()

    def save(self, *phases, directory=None, status="idle"):
        store = StateStore(directory or self.control)
        store.save(BuildState(status=status, completed_phases=list(phases),
                              phase_attempts={str(phase): 1 for phase in phases}))

    def append(self, machine, phase, *, repo=None, project=None, started_at=None):
        ref = HistoryRef(repo or self.repo, subprocess.run, machine)
        entry = make_entry(project or self.project, machine, "Second builder", phase, 1,
                           {"started_at": started_at}, None,
                           ended_at="2025-01-02T03:04:05+00:00")
        ref.append(entry, self.root / "scratch")
        return ref

    def test_backfill_writes_past_phases_from_state_and_artifacts(self):
        store = StateStore(self.control)
        folder = self.control / "artifacts" / "phase-2"
        folder.mkdir(parents=True)
        artifact = folder / "REVIEW_RESULT-1.json"
        artifact.write_text(json.dumps({"verdict": "REMEDIATE", "findings": [
            {"claim_key": "boundary", "path": "app.py", "status": "open",
             "claim": "Check the boundary.\n```py\nprivate_code()\n```"}]}))
        operation = Operation("phase-2:review-1:3", "review-1", 2, status="completed",
                              output_path=str(artifact), output_digest=hashlib.sha256(artifact.read_bytes()).hexdigest())
        state = BuildState(completed_phases=[2, 4], phase_attempts={"2": 3, "4": 1},
                           operations={operation.id: operation})
        store.save(state)
        self.command("backfill")
        entry = json.loads(git(self.repo, "show", f"{HISTORY_PREFIX}{self.machine}:phase-2/attempt-3.json"))
        self.assertEqual(entry["project_id"], self.project)
        self.assertEqual(entry["ended_at"], state.updated_at)
        self.assertEqual(entry["findings"][0]["claim"], "Check the boundary.")
        self.assertIn("phase-4/attempt-1.json", git(self.repo, "ls-tree", "-r", "--name-only",
                                                  HISTORY_PREFIX + self.machine))

    def test_second_run_changes_nothing(self):
        self.save(1)
        self.command("backfill")
        state_files = {path: path.read_bytes() for path in self.control.iterdir() if path.is_file()}
        refs = git(self.repo, "show-ref")
        self.assertIn("No missing build history", self.command("backfill"))
        self.assertEqual(git(self.repo, "show-ref"), refs)
        self.assertEqual({path: path.read_bytes() for path in state_files}, state_files)

    def test_second_run_after_recovering_stopped_phase_zero(self):
        StateStore(self.control).save(BuildState(current_phase=0, status="failed",
                                                escalation_code="REMEDIATION_NO_PROGRESS"))
        self.assertIn("Recorded build history for 1 phase", self.command("backfill"))
        self.assertIn("Phases 0 |", self.command("history"))
        self.assertIn("No missing build history", self.command("backfill"))

    def test_suffixed_state_folder_counts_as_same_project(self):
        copy = self.control.with_name(self.control.name + "-old")
        self.save(3)
        self.save(6, directory=copy, status="running")
        self.command("backfill")
        self.assertIn("Phases 3, 6", self.command("history"))
        self.assertFalse((copy / "supervisor.lock").exists())

    def test_backfill_skips_unreadable_state_copy(self):
        copy = self.control.with_name(self.control.name + "-invalid")
        self.save(3)
        self.save(6, directory=copy)
        (copy / "state.json").write_text("{}")
        self.assertIn(copy.name, self.command("backfill"))
        self.assertIn("Phases 3 |", self.command("history"))

    def test_refuses_stale_running_state_with_recovery_instructions(self):
        self.save(1, status="running")
        self.assertIn("Run `buildctl run` or `buildctl retry` to recover it.",
                      self.command("backfill", expected=2))
        self.assertFalse(git(self.repo, "for-each-ref", HISTORY_PREFIX))

    def test_refuses_while_running_with_supervisor_lock(self):
        self.save(1, status="idle")
        with StateStore(self.control).lock():
            self.assertIn("supervisor holds the project lock", self.command("backfill", expected=2))
        self.assertFalse(git(self.repo, "for-each-ref", HISTORY_PREFIX))

    def test_backfill_allows_a_checkpoint(self):
        StateStore(self.control).save(BuildState(
            completed_phases=[1], current_phase=2, status="human_escalation",
            escalation_code="CHECKPOINT_REQUIRED", phase_step="committed",
        ))
        self.command("backfill")
        self.assertIn("Phases 1 |", self.command("history"))

    def test_never_pushes(self):
        self.save(1)
        self.command("backfill")
        self.assertFalse(git(self.remote, "for-each-ref"))

    def test_history_lists_machines_and_filters_other_projects(self):
        self.append(self.machine, 1)
        self.append(self.other, 2)
        self.append(self.other, 3, project="other/project")
        view = self.command("history")
        self.assertIn(f"Project {self.project}", view)
        self.assertIn(f"{self.machine} (Second builder) | Phases 1", view)
        self.assertIn(f"{self.other} (Second builder) | Phases 2 | Newest 2025-01-02", view)

    def test_other_machine_push_is_fetched_and_prevents_duplicate_backfill(self):
        other_repo = self.root / "other"
        git(self.root, "init", str(other_repo))
        ref = self.append(self.other, 0, repo=other_repo)
        ref.push(str(self.remote))
        self.save(0)
        self.assertIn("No missing build history", self.command("backfill"))
        self.assertIn(f"{self.other} (Second builder) | Phases 0", self.command("history"))
        self.assertEqual(git(self.repo, "for-each-ref", "--format=%(refname)", HISTORY_REMOTE_PREFIX),
                         HISTORY_REMOTE_PREFIX + self.other)
        self.assertFalse(git(self.repo, "for-each-ref", HISTORY_PREFIX))

    def test_ext_remote_is_refused_before_git_runs(self):
        runner = Mock()
        with self.assertRaisesRegex(GitSafetyError, "HTTPS, SSH or a local path"):
            fetch_history(self.repo, "ext::disabled", runner)
        runner.assert_not_called()

    def test_option_and_other_helper_addresses_are_refused_before_git_runs(self):
        for address in ("-oProxyCommand=disabled:x", "-local", "file::disabled", "fd::0"):
            with self.subTest(address=address):
                runner = Mock()
                with self.assertRaises(GitSafetyError):
                    fetch_history(self.repo, address, runner)
                runner.assert_not_called()

    def test_fetch_disables_other_protocols_and_hooks(self):
        runner = Mock(side_effect=[subprocess.CompletedProcess([], 0, str(self.repo / ".git") + "\n"),
                                   subprocess.CompletedProcess([], 0)])
        fetch_history(self.repo, str(self.remote), runner)
        args, kwargs = runner.call_args
        argv = args[0]
        self.assertIn("protocol.allow=never", argv)
        self.assertIn("core.hooksPath=/dev/null", argv)
        self.assertEqual(kwargs["env"]["GIT_ALLOW_PROTOCOL"], "https:ssh:file")
        self.assertEqual(argv[-3:-1], ["--", str(self.remote)])

    def test_fetch_keeps_global_credential_helper(self):
        config = self.root / "global.gitconfig"
        field = "pass" + "word"
        config.write_text('[credential]\nhelper = "!f() { echo username=fixture; '
                          f'echo {field}=fixture; }}; f"\n')

        def runner(argv, **kwargs):
            if "rev-parse" in argv:
                return subprocess.run(argv, **kwargs)
            # Exercise Git's credential lookup with the fetch environment without a network request.
            credential = subprocess.run(
                [argv[0], "credential", "fill"],
                input="protocol=https\nhost=example.invalid\n\n", check=True, **kwargs,
            )
            self.assertIn("username=fixture", credential.stdout)
            return subprocess.run(argv, **kwargs)

        with patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(config)}):
            fetch_history(self.repo, str(self.remote), runner)

    def test_history_uses_local_and_cached_entries_when_remote_is_unavailable(self):
        self.append(self.other, 1).push(str(self.remote))
        self.command("history")
        git(self.repo, "update-ref", "-d", HISTORY_PREFIX + self.other)
        self.append(self.machine, 2)
        self.remote.rename(self.root / "offline.git")
        view = self.command("history")
        self.assertIn("Other machines' entries may be out of date", view)
        self.assertIn(f"{self.other} (Second builder) | Phases 1", view)
        self.assertIn(f"{self.machine} (Second builder) | Phases 2", view)
        self.assertIn("Could not fetch project history", self.command("backfill", expected=2))

    def test_sync_merges_diverged_refs_with_conflicting_attempt_paths(self):
        other_repo = self.root / "other"
        git(self.root, "init", str(other_repo))
        remote_ref = self.append(self.machine, 1, repo=other_repo, started_at="2025-01-01")
        remote_tip = remote_ref.head()
        remote_ref.push(str(self.remote))
        ref = self.append(self.machine, 1, started_at="2025-01-02")
        local_tip = ref.head()
        ref.sync("origin")
        ref.push("origin")
        self.assertEqual(git(self.repo, "show", "-s", "--format=%P", ref.ref), f"{local_tip} {remote_tip}")
        paths = git(self.remote, "ls-tree", "-r", "--name-only", ref.ref).splitlines()
        self.assertEqual(len(paths), 2)
        dates = {json.loads(git(self.remote, "show", f"{ref.ref}:{path}"))["started_at"] for path in paths}
        self.assertEqual(dates, {"2025-01-01", "2025-01-02"})

    def test_unpushed_entries_survive_fetch_from_own_machine(self):
        ref = self.append(self.machine, 4)
        ref.push(str(self.remote))
        self.append(self.machine, 5)
        tip = ref.head()
        self.assertIn("Phases 4, 5", self.command("history"))
        self.assertEqual(ref.head(), tip)
        self.assertNotEqual(git(self.repo, "rev-parse", HISTORY_REMOTE_PREFIX + self.machine), tip)
