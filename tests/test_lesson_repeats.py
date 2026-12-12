import subprocess
import tempfile
import unittest
from pathlib import Path

from buildctl.supervisor.git import GitManager
from buildctl.supervisor.lesson_repeats import collect_requests, repeat_groups
from buildctl.supervisor.lesson_requests import LessonRequestStore
from buildctl.supervisor.project_history import HistoryRef, make_entry, project_identity
from tests.test_history_backfill import git


def entry(phase, *, paid=True, key="missing-boundary-check", claim="A boundary check is missing.",
          kind="regression", project="sample", machine="a" * 32):
    finding = {"claim_key": key, "claim": claim, "kind": kind, "paid_fix_round": paid}
    return make_entry(project, machine, None, phase, 1, {"findings": [finding]}, None,
                      ended_at="2025-01-02T03:04:05+00:00")


class LessonRepeatsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.store = LessonRequestStore(self.root / "control")

    def test_fix_round_in_two_phases_makes_one_request(self):
        groups = repeat_groups("sample", [entry(1), entry(2)])
        added = self.store.add_requests(groups)
        self.assertEqual(len(added), 1)
        self.assertEqual(self.store.read_requests(), added)
        self.assertEqual(self.store.add_requests(groups), {})
        request = next(iter(added.values()))
        self.assertEqual([item["phase"] for item in request["evidence"]], [1, 2])

    def test_one_phase_makes_no_request_even_with_two_machines(self):
        self.assertEqual(repeat_groups("sample", [entry(1), entry(1, machine="b" * 32)]), {})

    def test_without_paid_fix_round_makes_no_request(self):
        groups = repeat_groups("sample", [entry(1), entry(2, paid=False)])
        self.assertEqual(self.store.add_requests(groups), {})
        self.assertFalse(self.store.folder.exists())

    def test_other_machine_repeat_is_fetched_from_remote(self):
        local = self.root / "project"
        other = self.root / "other"
        remote = self.root / "remote.git"
        git(self.root, "init", "--bare", str(remote))
        git(self.root, "init", str(local))
        git(self.root, "init", str(other))
        git(local, "remote", "add", "origin", str(remote))
        manager = GitManager(local, {})
        project, _ = project_identity(manager)
        machine = "b" * 32
        local_ref = HistoryRef(local, subprocess.run, "a" * 32)
        local_ref.append(entry(1, paid=False, project=project), self.root / "scratch")
        ref = HistoryRef(other, subprocess.run, machine)
        for phase in (2, 3):
            ref.append(entry(phase, project=project, machine=machine), self.root / "scratch")
        ref.push(str(remote))
        requests = collect_requests(manager, self.store)
        self.assertEqual(len(requests), 1)
        evidence = next(iter(requests.values()))["evidence"]
        self.assertEqual([(row["machine_id"], row["phase"]) for row in evidence], [(machine, 2), (machine, 3)])

    def test_declined_group_stays_closed_when_history_grows(self):
        history = [entry(1), entry(2)]
        key, = self.store.add_requests(repeat_groups("sample", history))
        self.store.decline(key, "The project already has a lesson for this.")
        self.assertIn(key, self.store.read_declines())
        self.assertEqual(self.store.read_requests(), {})
        history.append(entry(3, key="boundary-validation"))
        self.assertEqual(self.store.add_requests(repeat_groups("sample", history)), {})

    def test_same_history_gives_the_same_requests_in_order(self):
        history = [entry(10), entry(2), entry(8, key="missing-retry", claim="Retries are missing."),
                   entry(3, key="missing-retry", claim="Retries are missing.")]
        forward = repeat_groups("sample", history)
        reverse = repeat_groups("sample", reversed(history))
        self.assertEqual(len(forward), 2)
        self.assertEqual(list(forward.items()), list(reverse.items()))
        self.assertEqual(list(forward), sorted(forward))

    def test_claim_matches_after_removing_path_number_and_name(self):
        first = entry(1, key="bounds", claim="Bounds in app/main.py skip Alice after 12 retries.")
        second = entry(2, key="limits", claim="Bounds in src/worker.py skip Bob after 38 retries.")
        self.assertEqual(len(repeat_groups("sample", [first, second])), 1)
        second["findings"][0]["kind"] = "security"
        self.assertEqual(repeat_groups("sample", [first, second]), {})

    def test_saving_draft_keeps_request_signatures(self):
        key, = self.store.add_requests(repeat_groups("sample", [entry(1), entry(2)]))
        record = self.store.read_requests()[key]
        self.store.save_request(key, {"draft": "Check the boundary."})
        self.assertEqual(self.store.read_requests()[key], {**record, "draft": "Check the boundary."})
