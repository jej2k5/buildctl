import hashlib
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from buildctl.buildctl import Supervisor, main
from buildctl.supervisor.git import GitManager
from buildctl.supervisor.history_backfill import recover_data
from buildctl.supervisor.lesson_delivery import pinned_delivery
from buildctl.supervisor.lesson_files import Evidence, new_lesson, write_lesson
from buildctl.supervisor.lesson_measuring import measure_lessons, project_measurements
from buildctl.supervisor.lesson_pin import lesson_change_marker
from buildctl.supervisor.lesson_repeats import evidence_ref
from buildctl.supervisor.operations import PaidOperation
from buildctl.supervisor.project_history import (HistoryRef, capture_dismissals, capture_findings,
                                                 make_entry, mark_fix_round, project_identity)
from buildctl.supervisor.state import BuildState, Operation, StateStore
from tests import test_headless_debate

PROJECT = "example"
LOCAL = "a" * 32
REMOTE = "b" * 32
TODAY = datetime(2026, 12, 11, tzinfo=timezone.utc)


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          text=True, check=True).stdout.strip()


def lesson(lesson_id="L-1", *, practice=False, decided="2026-08-01", evidence=None):
    if evidence is None:
        evidence = () if practice else (Evidence(PROJECT, 1, "correctness", f"{LOCAL}/phase-1-attempt-1"),)
    return new_lesson(Path(f"{lesson_id}.md"), id=lesson_id, title=f"Keep boundary for {lesson_id}",
                      kind="practice" if practice else "lesson", status="active", decided=decided,
                      check=f"Check boundary for {lesson_id}.", languages=("any",), paths=("**",),
                      roles=("reviewer",), body="Keep the boundary.", evidence=evidence,
                      decided_by="Operator" if practice else None)


def finding(citation=None, *, after_fix=False, verdict="REMEDIATE", path="example.py"):
    return {"kind": "correctness", "claim": "Boundary is missing.", "claim_key": "missing-boundary",
            "path": path, "lesson_id": citation, "verdict": verdict, "after_fix_round": after_fix}


def entry(phase, *, findings=(), delivered=(), machine=LOCAL, date=None, project=PROJECT):
    date = date or TODAY - timedelta(days=10 - phase)
    calls = [{"role": "reviewer", "lesson_ids": list(delivered)}] if delivered else []
    return {"project_id": project, "machine_id": machine, "phase": phase, "attempt": 1,
            "started_at": date.isoformat(), "ended_at": date.isoformat(), "lesson_calls": calls,
            "findings": list(findings)}


class LessonMeasuringTests(unittest.TestCase):
    def measure(self, records, item=None, clock=lambda: TODAY):
        item = item or lesson()
        return measure_lessons([item], PROJECT, [], records, clock=clock)[item.id]

    def test_trends_and_review_timing(self):
        baseline = [entry(1, findings=[finding()]), entry(2, findings=[finding(after_fix=True)])]
        for expected, count in (("Gone", 0), ("Fading", 1), ("Still recurring", 2)):
            with self.subTest(trend=expected):
                later = [entry(3, delivered=["L-1"], findings=[finding()] if count else []),
                         entry(4, findings=[finding("L-1", after_fix=True)] if count == 2 else [])]
                row = self.measure(list(reversed(baseline + later)))
                self.assertEqual(row["trend"], expected)
                self.assertEqual(row["before_pin"],
                                 {"count": 2, "first_review": 1, "after_fix_round": 1, "unknown_timing": 0})
                self.assertEqual(row["after_pin"]["count"], count)
                self.assertEqual(row["after_pin"]["first_review"], int(count > 0))
                self.assertEqual(row["after_pin"]["after_fix_round"], int(count == 2))
                self.assertEqual(row["cited"], int(count == 2))

    def test_shared_evidence_matches_without_the_source_projects_history(self):
        lesson_id = "S-other-1"
        ref = evidence_ref({"machine_id": REMOTE, "phase": 5, "attempt": 1, "finding": finding()})
        item = lesson(lesson_id, evidence=(Evidence("other", 5, "correctness", ref),))
        unrelated = {**finding(), "claim_key": "bad-count", "claim": "Count is wrong."}
        row = self.measure([entry(1, findings=[finding(), unrelated]),
                            entry(2, delivered=[lesson_id])], item)
        self.assertEqual(row["before_pin"]["count"], 1)
        self.assertEqual(row["trend"], "Gone")

    def test_clock_flags_at_sixty_days(self):
        records = [entry(1, delivered=["L-1"], date=TODAY - timedelta(days=60))]
        self.assertTrue(self.measure(records)["unmatched_60_days"])
        just_under = lambda: TODAY - timedelta(seconds=1)
        self.assertFalse(self.measure(records, clock=just_under)["unmatched_60_days"])
        self.assertTrue(self.measure([])["unmatched_60_days"])
        self.assertFalse(self.measure([], lesson(decided="2026-12-01"))["unmatched_60_days"])

    def test_overruled_practices_use_strict_majority_and_at_least_three(self):
        practice = lesson(practice=True)
        dismissed = finding("L-1", verdict="dismissed")
        ruled = {**finding("L-1"), "overruled": True}
        records = [entry(1, findings=[dismissed], delivered=["L-1"]), entry(2, findings=[ruled]),
                   entry(3, findings=[dismissed]), entry(4, findings=[finding("L-1")]),
                   entry(5, findings=[finding("L-1")]), entry(6, findings=[finding("L-1")])]
        self.assertFalse(self.measure(records[:2], practice)["often_overruled"])
        self.assertFalse(self.measure(records, practice)["often_overruled"])
        self.assertEqual(self.measure(records[:5], practice),
                         {"delivered": 1, "cited": 5, "overruled": 3, "often_overruled": True})
        self.assertTrue(self.measure(records[:5])["often_overruled"])
        self.assertFalse(self.measure(records)["often_overruled"])

    def test_history_records_review_timing_and_marks_only_dropped_findings(self):
        state = {}
        first = {**finding(), "id": "first", "rationale": "Lesson L-1. Missing.", "status": "open"}
        later = {**first, "id": "later", "path": "later.py"}
        capture_findings(state, {"findings": [first], "verdict": "REMEDIATE"}, after_fix_round=False)
        mark_fix_round(state)
        capture_findings(state, {"findings": [later], "verdict": "REMEDIATE"}, after_fix_round=False)
        capture_dismissals(state, {"status": "agreement", "finding_dispositions": [
            {"finding_id": "later", "disposition": "dropped"},
        ]}, [first, later])
        recorded = make_entry(PROJECT, LOCAL, None, 1, 1, state, None)["findings"]
        self.assertFalse(recorded[0]["after_fix_round"])
        self.assertTrue(recorded[0]["paid_fix_round"])
        self.assertNotIn("overruled", recorded[0])
        self.assertTrue(recorded[1]["after_fix_round"])
        self.assertTrue(recorded[1]["overruled"])
        self.assertEqual(recorded[1]["lesson_id"], "L-1")


class LessonHistoryTimingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = StateStore(self.root / "control")

    def test_gate_fix_round_before_first_review(self):
        supervisor = Supervisor.__new__(Supervisor)
        supervisor.store = self.store
        supervisor.config = {"roles": {"implementer": {"network": False}}}
        state = BuildState()
        supervisor._start_agent_operation(
            state, SimpleNamespace(number=1), "phase-1:remediate-1:1", "remediate-1",
            PaidOperation.REMEDIATION, self.root / "result.json", "implementer", self.root)
        capture_findings(state.phase_history, {"verdict": "REMEDIATE",
                          "findings": [{**finding(), "status": "open"}]}, after_fix_round=False)
        first, = state.phase_history["findings"]
        self.assertFalse(first["after_fix_round"])
        self.assertFalse(first["paid_fix_round"])

    def test_backfill_records_docs_send_back_after_review(self):
        folder = self.store.directory / "artifacts" / "phase-1"
        folder.mkdir(parents=True)
        state = BuildState()
        for index, kind in enumerate(("document-1-1", "review-1", "document-1-2", "review-2")):
            operation_id = f"phase-1:{kind}:1"
            output = folder / f"{kind}.json"
            report = {"verdict": "REMEDIATE",
                      "findings": [{**finding(path=f"file{index}.md"), "status": "open"}]}
            output.write_text(json.dumps(report))
            state.operations[operation_id] = Operation(
                operation_id, kind, 1, status="completed", output_path=str(output),
                output_digest=hashlib.sha256(output.read_bytes()).hexdigest(),
                started_at=f"2026-12-11T00:00:0{index}+00:00")
        first, second = recover_data(self.store, state, 1, 1, None)["findings"]
        self.assertFalse(first["after_fix_round"])
        self.assertTrue(first["paid_fix_round"])
        self.assertTrue(second["after_fix_round"])


class LessonDebateTests(test_headless_debate.Harness):
    def test_operator_overruled_citation_survives_reload_and_replay(self):
        state = self.state()
        cited = {**test_headless_debate.FINDING, "rationale": "Lesson L-1. Check the boundary."}
        state.findings["key-1"] = cited
        capture_findings(state.phase_history, {"verdict": "REMEDIATE", "findings": [cited]},
                         after_fix_round=False)
        self.stall(state)
        state = self.supervisor.store.load()
        with patch("buildctl.buildctl.ruling_lessons.queue"):
            self.supervisor.decide_debate("code-stands", "", state.pending_debate.nonce)
        saved = self.supervisor.store.load()
        self.assertTrue(saved.phase_history["findings"][0].pop("overruled"))
        # Replay a decision saved by an older buildctl that omitted the history mark.
        self.supervisor.store.save(saved)
        phase = test_headless_debate.PHASE
        self.supervisor._consume_debate_decision(saved, phase, None, self.root,
                                                 {"debate": self.result_path}, {})
        replayed = self.supervisor.store.load()
        record = make_entry(PROJECT, LOCAL, None, phase.number, 1, replayed.phase_history, None)
        self.assertTrue(record["findings"][0]["overruled"])
        self.assertEqual(measure_lessons([lesson()], PROJECT, [], [record])["L-1"]["overruled"], 1)


class LessonCommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.repo = self.base / PROJECT
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--allow-empty", "-m", "Initial")
        self.folder = self.repo / "lessons"
        self.folder.mkdir()
        self.control = self.base / "control"

    def cli(self, *args):
        output = io.StringIO()
        env = {"BUILDCTL_STATE_DIR": str(self.control), "BUILDCTL_SUBPROCESS_ROLE": ""}
        with patch.dict("os.environ", env), redirect_stdout(output):
            self.assertEqual(main(["--repo", str(self.repo), "lessons", *args]), 0)
        return output.getvalue()

    def delivery(self, config=None):
        phase = SimpleNamespace(allowed_paths=("**",))
        return pinned_delivery(self.repo, config or {}, "reviewer", phase).delivered

    def test_retire_pending_applies_without_committing_and_stops_delivery(self):
        path = self.folder / "L-1.md"
        write_lesson(path, lesson())
        head = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self.delivery(), ("L-1",))
        self.cli("retire", "L-1", "--reason", "The boundary check moved to the gate.")
        queued = json.loads(self.cli("pending", "--json"))["pending"]
        self.assertEqual(queued[0]["id"], "L-1")
        self.assertEqual(queued[0]["retirement"]["reason"], "The boundary check moved to the gate.")
        self.assertEqual(queued[0]["text"], "Retire L-1. The boundary check moved to the gate.")
        self.assertEqual(path.read_bytes(), lesson().raw)
        self.assertIsNone(lesson_change_marker(self.control))
        self.cli("apply")
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.repo, "diff", "--cached", "--name-only"), "")
        self.assertEqual(self.delivery(), ())
        self.assertIn(b"status: retired", path.read_bytes())
        self.assertIsNotNone(lesson_change_marker(self.control))
        self.assertEqual(json.loads(self.cli("pending", "--json"))["pending"], [])

    def test_retire_shared_preserves_copy_and_other_deliveries(self):
        shared = self.folder / "shared"
        shared.mkdir()
        pin = {"source": str(self.base / "shared.git"), "commit": "a" * 40}
        (shared / "source.json").write_text(json.dumps(pin))
        for lesson_id in ("S-example-1", "S-example-2"):
            write_lesson(shared / f"{lesson_id}.md", lesson(lesson_id))
        before = {path.name: path.read_bytes() for path in shared.iterdir()}
        config = {"lessons": {"shared": pin}}
        self.assertEqual(set(self.delivery(config)), {"S-example-1", "S-example-2"})
        self.cli("retire", "S-example-1", "--reason", "This project outgrew the check.")
        record = self.folder / "retired" / "S-example-1.json"
        self.assertFalse(record.exists())
        self.cli("apply")
        self.assertEqual(json.loads(record.read_text())["id"], "S-example-1")
        self.assertEqual({path.name: path.read_bytes() for path in shared.iterdir()}, before)
        self.assertEqual(self.delivery(config), ("S-example-2",))

    def test_list_fetches_a_problem_seen_only_on_second_machine(self):
        remote = self.base / "origin.git"
        git(self.base, "init", "--bare", str(remote))
        git(self.repo, "remote", "add", "origin", str(remote))
        manager = GitManager(self.repo, {})
        project, _ = project_identity(manager)
        item = lesson(evidence=(Evidence(project, 1, "correctness", f"{REMOTE}/phase-1-attempt-1"),))
        write_lesson(self.folder / "L-1.md", item)
        ref = HistoryRef(remote, subprocess.run, REMOTE)
        ref.append(entry(1, findings=[finding()], machine=REMOTE, project=project), self.base / "scratch")
        local_ref = HistoryRef(self.repo, subprocess.run, LOCAL)
        local_ref.append(entry(2, delivered=["L-1"], project=project), self.base / "scratch")
        ref.append(entry(3, findings=[finding("L-1")], machine=REMOTE, project=project), self.base / "scratch")
        self.assertIn("Still recurring", self.cli("list"))
        listed = json.loads(self.cli("list", "--json"))["lessons"][0]["measurement"]
        self.assertEqual(listed, project_measurements(manager, [item])[item.id])
        self.assertEqual(listed["before_pin"]["count"], 1)
        self.assertEqual(listed["after_pin"]["count"], 1)

    def test_list_keeps_lessons_when_history_fetch_fails(self):
        git(self.repo, "remote", "add", "origin", str(self.base / "missing.git"))
        write_lesson(self.folder / "L-1.md", lesson())
        output = self.cli("list")
        self.assertIn("L-1", output)
        self.assertIn("Measurements unavailable.", output)
        listing = json.loads(self.cli("list", "--json"))
        self.assertEqual(listing["lessons"][0]["id"], "L-1")
        self.assertIsNone(listing["lessons"][0]["measurement"])
        self.assertIn("Check the remote address and access.", listing["measurement_unavailable"])
