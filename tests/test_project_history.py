import json
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation, Supervisor
from buildctl.supervisor.evidence import EVIDENCE_REF
from buildctl.supervisor.git import GitManager, GitSafetyError
from buildctl.supervisor.operations import PaidOperation
from buildctl.supervisor.project_history import (HISTORY_PREFIX, HistoryRef, capture_debate, capture_findings,
                                                 machine_identity, next_attempt_fix, project_identity)
from buildctl.supervisor.state import BuildState, Operation, StateStore


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


class ProjectHistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.repo = self.root / "project"
        self.remote = self.root / "remote.git"
        git(self.root, "init", "--bare", str(self.remote))
        git(self.root, "init", "-b", "main", str(self.repo))
        git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--allow-empty", "-m", "Initial commit")
        git(self.repo, "branch", "build/phase-1")
        self.phase = SimpleNamespace(number=1, merge_policy="auto")
        self.supervisor = self.make_supervisor(self.repo, "first")

    def make_supervisor(self, repo, name, *, push=False, recording="on"):
        supervisor = Supervisor.__new__(Supervisor)
        supervisor.root = repo
        supervisor.runner = subprocess.run
        supervisor.control_root = self.root / name
        supervisor._history_home = supervisor.control_root
        supervisor.phases = [self.phase]
        supervisor.store = StateStore(supervisor.control_root)
        supervisor.config = {"git": {"push": push, "remote": "origin", "create_pr": False},
                             "evidence": {"recording": recording}, "checkpoints": {"mvp_completion": 99},
                             "roles": {"implementer": {"network": False}},
                             "limits": {"max_consecutive_failures": 5, "max_phase_minutes": 10}}
        supervisor.git = GitManager(repo, supervisor.config)
        return supervisor

    def state(self, supervisor=None, attempt=1):
        supervisor = supervisor or self.supervisor
        state = BuildState(current_phase=1, phase_attempts={"1": attempt}, status="running",
                           phase_history={"started_at": "2026-12-09T10:00:00+00:00"})
        supervisor.store.save(state)
        return state

    def ref(self, supervisor=None):
        return HISTORY_PREFIX + machine_identity((supervisor or self.supervisor)._history_home)

    def read(self, attempt=1):
        return json.loads(git(self.repo, "show", f"{self.ref()}:phase-1/attempt-{attempt}.json"))

    def finding(self, state, claim="Boundary is missing.", status="open"):
        capture_findings(state.phase_history, {"verdict": "REMEDIATE", "findings": [
            {"claim_key": "boundary", "kind": "correctness", "path": "src/example.py", "line": 4,
             "claim": claim, "rationale": "Calls reach the wrong layer.", "status": status,
             "required_change": "Ignored extra field."},
        ]})

    def connect_remote(self):
        git(self.repo, "remote", "add", "origin", str(self.remote))

    def test_finished_phase_writes_one_entry_with_exact_fields(self):
        state = self.state()
        self.finding(state)
        capture_debate(state.phase_history, 1, implementer="Keep the call.", reviewer="Move the call.",
                       result="Move the call.", operator_answer="finding-stands", operator_note="Keep the boundary.")
        self.supervisor._implementer_result(state, {"status": "complete", "summary": "Moved the call."})
        with patch.dict("os.environ", BUILDCTL_MACHINE_LABEL="Build server"):
            self.supervisor._finish_phase(state, self.phase, "build/phase-1")
        self.supervisor._finish_phase(state, self.phase, "build/phase-1")
        self.assertEqual(git(self.repo, "rev-list", "--count", self.ref()), "1")
        entry = self.read()
        self.assertEqual(set(entry), {"project_id", "machine_id", "machine_label", "phase", "attempt", "findings",
                                      "debates", "handoff_summary", "stop_code", "stop_reason", "started_at",
                                      "ended_at", "buildctl_version", "lesson_calls"})
        self.assertEqual(set(entry["findings"][0]), {"claim_key", "kind", "path", "line", "claim", "rationale",
                                                     "verdict", "paid_fix_round", "lesson_id"})
        self.assertEqual(entry["debates"], [{"number": 1, "implementer": "Keep the call.", "reviewer": "Move the call.",
                                             "result": "Move the call.", "operator_answer": "finding-stands",
                                             "operator_note": "Keep the boundary."}])
        self.assertEqual(entry["handoff_summary"], "Moved the call.")
        self.assertEqual(entry["machine_label"], "Build server")
        self.assertIsNone(entry["stop_code"])
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_stopped_phase_records_plain_reason_and_pushes_with_next_receipt(self):
        self.connect_remote()
        self.supervisor.config["git"]["push"] = True
        state = self.state()
        with self.assertRaises(HumanEscalation):
            self.supervisor._escalate(state, "REVIEW_BLOCKED", "Private detail.")
        self.assertEqual(git(self.repo, "rev-list", "--count", self.ref()), "1")
        self.assertFalse(git(self.remote, "for-each-ref", HISTORY_PREFIX))
        self.assertEqual(self.read()["stop_code"], "REVIEW_BLOCKED")
        self.assertTrue(self.read()["stop_reason"])
        state = self.state(attempt=2)
        git(self.repo, "update-ref", EVIDENCE_REF, "HEAD")
        self.supervisor._finish_phase(state, self.phase, "build/phase-1")
        self.assertEqual(git(self.remote, "rev-list", "--count", self.ref()), "2")
        self.assertEqual(git(self.remote, "rev-parse", EVIDENCE_REF), git(self.repo, "rev-parse", EVIDENCE_REF))

    def test_push_without_receipts_leaves_history_local(self):
        self.connect_remote()
        self.supervisor.config["git"]["push"] = True
        self.supervisor.config["evidence"]["recording"] = "off"
        git(self.repo, "update-ref", EVIDENCE_REF, "HEAD")
        self.supervisor._finish_phase(self.state(), self.phase, "build/phase-1")
        self.assertTrue(self.read())
        self.assertEqual(git(self.remote, "for-each-ref", HISTORY_PREFIX, EVIDENCE_REF), "")

    def test_credential_remote_normalizes_and_redacts(self):
        credential = "private" + "Value823"
        git(self.repo, "remote", "add", "origin", f"https://person:{credential}@github.com/Org/Repo.git")
        other = self.root / "second"
        git(self.root, "init", str(other))
        git(other, "remote", "add", "origin", "git@github.com:org/repo")
        self.assertEqual(project_identity(self.supervisor.git)[0], "github.com/org/repo")
        self.assertEqual(project_identity(GitManager(other, self.supervisor.config))[0], "github.com/org/repo")
        state = self.state()
        self.finding(state, "The value was " + credential)
        self.supervisor._finish_phase(state, self.phase, "build/phase-1")
        self.assertNotIn(credential, json.dumps(self.read()))
        self.assertIn("[REDACTED]", self.read()["findings"][0]["claim"])

    def test_no_code_diff_or_prompt_in_entry_and_text_cap(self):
        secret = "gh" + "p_" + ("A1b2" * 9)
        state = self.state()
        self.finding(state, "The boundary is missing.\n- Keep the boundary.\n+ Check the caller.\n"
                           "```py\nfenced_code()\n```\n"
                           "    indented_code()\n\tdiff_in_indent()\n"
                           "diff --git a/x b/x\nindex 555..666\n--- a/x\n+++ b/x\n"
                           "@@ -1 +1 @@\n- before_code()\n+ after_code()\nCheck the boundary.")
        state.phase_history["summary"] = "before " + ("x" * 1488) + " " + secret + " after"
        capture_debate(state.phase_history, 1, reviewer="PINNED OUTPUT CONTRACT\nA pasted prompt.")
        self.supervisor._finish_phase(state, self.phase, "build/phase-1")
        entry = self.read()
        self.assertEqual(entry["findings"][0]["claim"], "The boundary is missing.\n- Keep the boundary.\n"
                                                      "+ Check the caller.\nCheck the boundary.")
        self.assertEqual(len(entry["handoff_summary"]), 1500)
        self.assertNotIn(secret[:4], entry["handoff_summary"])
        self.assertIsNone(entry["debates"][0]["reviewer"])

    def test_first_commit_and_machine_identity(self):
        initial = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--allow-empty", "-m", "Second commit")
        self.assertEqual(project_identity(self.supervisor.git)[0], initial)
        identity = machine_identity(self.supervisor._history_home)
        self.assertEqual(machine_identity(self.supervisor._history_home), identity)
        self.assertNotEqual(identity, socket.gethostname())
        self.assertRegex(identity, r"^[a-f0-9]{32}$")

    def test_two_machines_push_distinct_references(self):
        self.connect_remote()
        git(self.repo, "push", "origin", "main")
        git(self.repo, "update-ref", EVIDENCE_REF, "HEAD")
        self.supervisor.config["git"]["push"] = True
        self.supervisor._finish_phase(self.state(), self.phase, "build/phase-1")
        second_repo = self.root / "second-project"
        git(self.root, "clone", "-b", "main", str(self.remote), str(second_repo))
        git(second_repo, "branch", "build/phase-1")
        git(second_repo, "update-ref", EVIDENCE_REF, "HEAD")
        second = self.make_supervisor(second_repo, "second", push=True)
        second._finish_phase(self.state(second), self.phase, "build/phase-1")
        self.assertNotEqual(self.ref(), self.ref(second))
        self.assertEqual(set(git(self.remote, "for-each-ref", "--format=%(refname)", HISTORY_PREFIX).splitlines()),
                         {self.ref(), self.ref(second)})

    def test_same_machine_clones_extend_remote_history(self):
        self.connect_remote()
        git(self.repo, "push", "origin", "main")
        git(self.repo, "update-ref", EVIDENCE_REF, "HEAD")
        self.supervisor.config["git"]["push"] = True
        self.supervisor._finish_phase(self.state(), self.phase, "build/phase-1")
        first_tip = git(self.remote, "rev-parse", self.ref())
        clone = self.root / "same-machine-clone"
        git(self.root, "clone", "-b", "main", str(self.remote), str(clone))
        git(clone, "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--allow-empty", "-m", "Second clone phase")
        git(clone, "branch", "build/phase-1")
        git(clone, "update-ref", EVIDENCE_REF, "HEAD")
        second = self.make_supervisor(clone, "second", push=True)
        second._history_home = self.supervisor._history_home
        git(clone, "remote", "set-url", "origin", self.remote.as_uri())
        project = project_identity(self.supervisor.git)[0]
        self.assertEqual(project_identity(second.git)[0], project)
        self.assertRegex(project, r"^local:[a-f0-9]{64}$")
        state = self.state(second)
        state.phase_history["started_at"] = "2026-12-09T11:00:00+00:00"
        second._finish_phase(state, self.phase, "build/phase-1")
        self.assertEqual(git(self.remote, "rev-parse", self.ref() + "^"), first_tip)
        self.assertEqual(git(self.remote, "rev-list", "--count", self.ref()), "2")
        self.assertEqual(len(git(self.remote, "ls-tree", "-r", "--name-only", self.ref()).splitlines()), 2)
        self.assertEqual(git(self.remote, "rev-parse", EVIDENCE_REF), git(clone, "rev-parse", "HEAD"))

    def test_rejected_publication_retries_same_attempt_and_records_success(self):
        self.connect_remote()
        git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--allow-empty", "-m", "Remote phase is ahead")
        git(self.repo, "push", "origin", "HEAD:refs/heads/build/phase-1")
        git(self.repo, "update-ref", EVIDENCE_REF, "HEAD")
        self.supervisor.config["git"]["push"] = True
        self.supervisor._run_phase = lambda state, phase: self.supervisor._finish_phase(
            state, phase, "build/phase-1")
        state = self.state()
        state.phase_step = "committed"
        with self.assertRaises(GitSafetyError):
            self.supervisor._run_selected(state, [self.phase])
        self.assertFalse(git(self.repo, "for-each-ref", HISTORY_PREFIX))
        self.assertEqual(git(self.remote, "for-each-ref", HISTORY_PREFIX, EVIDENCE_REF), "")
        # A fast-forward fixes the rejected push.
        git(self.repo, "branch", "-f", "build/phase-1", "HEAD")
        self.supervisor.retry()
        self.supervisor._run_selected(self.supervisor.store.load(), [self.phase])
        self.assertIsNone(self.read()["stop_code"])
        self.assertEqual(git(self.remote, "rev-list", "--count", self.ref()), "1")

    def test_history_push_rejection_preserves_receipts_and_phase_publication(self):
        self.connect_remote()
        self.supervisor.config["git"]["push"] = True
        git(self.remote, "config", "receive.hideRefs", HISTORY_PREFIX)
        git(self.repo, "update-ref", EVIDENCE_REF, "HEAD")
        state = self.state()
        self.supervisor._finish_phase(state, self.phase, "build/phase-1")
        self.assertEqual(state.completed_phases, [1])
        self.assertTrue(self.read())
        self.assertFalse(git(self.remote, "for-each-ref", HISTORY_PREFIX))
        self.assertEqual(git(self.remote, "rev-parse", EVIDENCE_REF), git(self.repo, "rev-parse", EVIDENCE_REF))
        self.assertEqual(git(self.remote, "rev-parse", "build/phase-1"),
                         git(self.repo, "rev-parse", "build/phase-1"))
        self.assertEqual(state.history[-2]["event"], "history_write_failed")

    def test_timeout_reconciles_and_records_success(self):
        state = self.state()
        operation = Operation("phase-1:implement:1", "implement", 1, status="unknown")
        state.operations[operation.id] = operation
        with self.assertRaisesRegex(HumanEscalation, "OPERATION_TIMEOUT_UNKNOWN"):
            self.supervisor._escalate(state, "OPERATION_TIMEOUT_UNKNOWN", operation.id)
        self.assertFalse(git(self.repo, "for-each-ref", HISTORY_PREFIX))
        self.supervisor.reconcile(operation.id, "authorize-retry")
        state = self.supervisor.store.load()
        self.assertEqual(state.current_phase, self.phase.number)
        self.finding(state)
        self.supervisor._finish_phase(state, self.phase, "build/phase-1")
        self.assertIsNone(self.read()["stop_code"])
        self.assertEqual(len(self.read()["findings"]), 1)
        self.assertEqual(git(self.repo, "rev-list", "--count", self.ref()), "1")

    def test_history_append_failure_preserves_stop_and_retry(self):
        secret = "gh" + "p_" + ("A1b2" * 9)
        with patch.object(HistoryRef, "append", side_effect=OSError("Could not write " + secret)):
            with self.assertRaisesRegex(HumanEscalation, "REVIEW_BLOCKED"):
                self.supervisor._escalate(self.state(), "REVIEW_BLOCKED", "Still open.")
            stopped = self.supervisor.store.load()
            self.assertEqual(stopped.escalation_code, "REVIEW_BLOCKED")
            self.assertEqual(stopped.history[-1]["event"], "history_write_failed")
            self.assertIn("[REDACTED]", stopped.history[-1]["detail"])
            self.assertNotIn(secret, stopped.history[-1]["detail"])
            self.supervisor.retry()
        self.assertEqual(self.supervisor.store.load().status, "idle")

    def test_fix_round_and_link_to_next_attempt(self):
        state = self.state()
        self.finding(state)
        self.supervisor._start_agent_operation(state, self.phase, "phase-1:remediate-1:1", "remediate-1",
                                               PaidOperation.REMEDIATION, self.root / "result.json",
                                               "implementer", self.repo)
        with self.assertRaises(HumanEscalation):
            self.supervisor._escalate(state, "REVIEW_BLOCKED", "Still open.")
        first = self.read()
        self.assertTrue(first["findings"][0]["paid_fix_round"])
        state = self.state(attempt=2)
        self.finding(state, status="resolved")
        state.phase_history["summary"] = "Moved the call behind the adapter."
        self.supervisor._finish_phase(state, self.phase, "build/phase-1")
        self.assertEqual(next_attempt_fix(first, self.read(2), first["findings"][0]),
                         "Moved the call behind the adapter.")
        self.assertEqual(first, self.read())
        self.assertFalse(self.read(2)["findings"][0]["paid_fix_round"])
