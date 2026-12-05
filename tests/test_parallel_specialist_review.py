import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation
from buildctl.supervisor.budget import BudgetLedger
from buildctl.supervisor.evidence import EvidenceStore, build_manifest, phase_records
from tests import test_generated_review as fixture


FAKE_REVIEWER = """
import json
import os
import re
import sys
import time
from pathlib import Path

root = Path(sys.argv[1])
prompt = sys.stdin.read()
binding = json.JSONDecoder().raw_decode(prompt.split("TRUSTED DELTA BINDING\\n", 1)[1])[0]
assignment = Path.cwd().name
ledger = [json.loads(line) for line in (root / "control" / "costs.jsonl").read_text().splitlines()]
assert sorted(row["provider"] for row in ledger) == [
    "review", "review_combine", "review_specialist", "review_specialist"
]
assert len({row["operation_id"] for row in ledger}) == 4
if 'label="partial_reviews"' in prompt:
    assert sys.argv[sys.argv.index("--disallowedTools") + 1] == "Agent,Task"
    assert len(list(root.glob("started-*"))) == 3
    assert 'label="review_outline"' in prompt
    assert "Look only for problems between the areas" in prompt
    assert all(label in prompt for label in ("specialist:python", "specialist:generator", "generalist"))
    fields = ("protocol_version", "governance_sha", "snapshot_digest", "base_sha", "phase", "delta_id",
              "evidence_digest", "reviewer")
    report = {key: binding[key] for key in fields}
    coverage = [{**{key: item[key] for key in ("path", "digest", "change_type")},
                 "disposition": item.get("disposition", "clear"), "finding_refs": [], "unreviewed": False}
                for item in binding["coverage_obligations"]]
    verdict = "HUMAN_ESCALATION" if (root / "file-findings").exists() else "PASS"
    if (root / "combine-hold").exists():
        verdict = "REMEDIATE"
    report.update(schema_version=2, attempt=1, verdict=verdict, findings=[], coverage=coverage)
    print(json.dumps({"type": "result", "result": json.dumps(report)}))
    sys.exit(0)
assert 'label="review_outline"' in prompt
assert ("specialist brief " + assignment in prompt) == (assignment != "3")
assert "--tools" in sys.argv
assert ("Read,Grep,Glob,Skill" if assignment == "1" else "Read,Grep,Glob") in sys.argv
assert sys.argv[sys.argv.index("--disallowedTools") + 1] == "Agent,Task"
files = json.loads(json.loads(re.search(r'label="changed_files"[^>]*>\\n(.*?)\\n</UNTRUSTED', prompt, re.S)[1]))
paths = ["output.txt"] if assignment == "3" else ["generate.py"]
assert [item["path"] for item in files] == paths
assert [item.name for item in Path.cwd().iterdir() if not item.name.startswith(".")] == paths
observed = {"workspace": str(Path.cwd()), "temp": os.environ["TMPDIR"], "output": sys.argv[2]}
(root / ("started-" + assignment)).write_text(json.dumps(observed))
deadline = time.monotonic() + 8
while len(list(root.glob("started-*"))) < 3:
    if time.monotonic() >= deadline:
        raise RuntimeError("the other reviewers did not start")
    time.sleep(0.02)

fields = ("protocol_version", "governance_sha", "snapshot_digest", "base_sha", "phase", "delta_id",
          "evidence_digest", "reviewer")
report = {key: binding[key] for key in fields}
coverage = [{**{key: item[key] for key in ("path", "digest", "change_type")},
             "disposition": item.get("disposition", "clear"), "finding_refs": [], "unreviewed": False}
            for item in binding["coverage_obligations"]]
if (root / "misroute-coverage").exists() and assignment == "1":
    coverage[0]["path"] = "output.txt"
verdict, findings = "PASS", []
if (root / "partial-hold").exists():
    verdict = "HUMAN_ESCALATION"
if (root / "file-findings").exists() and assignment in ("1", "2"):
    verdict = "HUMAN_ESCALATION" if assignment == "1" else "REMEDIATE"
    findings = [{"id": "a", "path": paths[0], "line": 1, "claim_key": "bad_output",
                 "claim": "The generator writes the wrong value.", "kind": "correctness",
                 "rationale": "The generated value has the wrong length.",
                 "required_change": "Write the expected value.", "evidence_digest": files[0]["digest"],
                 "violated_invariant": "expected_value", "status": "open", "treatment": "fix",
                 "severity": "CRITICAL" if assignment == "1" else "HIGH"}]
    coverage[0].update(disposition="finding_refs", finding_refs=["a"])
report.update(schema_version=2, attempt=1, verdict=verdict, findings=findings, coverage=coverage)
print(json.dumps({"type": "result", "result": json.dumps(report)}))
"""


class ParallelSpecialistReviewTests(unittest.TestCase):
    def setUp(self):
        run = fixture.GeneratedReviewTests()
        self.addCleanup(run.doCleanups)
        run.setUp()
        self.phase_run = run
        supervisor = run.supervisor
        repo = supervisor.root
        executable = repo / "claude"
        executable.write_text(f"#!{sys.executable}\n" + FAKE_REVIEWER)
        executable.chmod(0o700)
        run.phase.specialists = ("python", "generator")
        briefs = repo / "prompts" / "specialists"
        briefs.mkdir(parents=True)
        for index, name in enumerate(run.phase.specialists, 1):
            (briefs / f"{name}.md").write_text(f"specialist brief {index}\n")
        skill = repo / "skills" / "python-review"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: python-review\ndescription: Check Python files\n---\n")
        run.config.update({
            "specialists": {
                "python": {"paths": ["*.py"], "brief": "prompts/specialists/python.md",
                           "skills": ["python-review"], "reviewer_only": True},
                "generator": {"paths": ["generate.py"], "brief": "prompts/specialists/generator.md",
                              "reviewer_only": True},
            },
            "skills": {"python-review": {}},
            "_skills_root": str(repo),
            "operation_cost_usd": {"review_specialist": 2, "review": 1, "review_combine": 2},
        })
        run.config["roles"]["reviewer"].update(
            command=[str(executable), str(repo), "{output}", "{prompt}", "--tools", "Read,Grep,Glob",
                     "--output-format", "stream-json", "--verbose"],
            network=False, auth_mode="none",
        )
        run.config["limits"]["max_review_format_attempts"] = 1
        supervisor.budget = BudgetLedger(supervisor.control_root, 7)
        supervisor.evidence = EvidenceStore(supervisor.control_root)

    def run_phase(self):
        run = self.phase_run
        operation = run.supervisor._agent_operation

        def launch(*args, **kwargs):
            return {"status": "complete"} if args[2] == "implement" else operation(*args, **kwargs)

        with patch.object(run.supervisor, "_agent_operation", side_effect=launch) as serial, \
                patch.object(run.supervisor.git, "apply_and_commit", side_effect=fixture.ReachedCommit):
            try:
                run.supervisor._run_phase(run.state, run.phase)
            except HumanEscalation as exc:
                exc.add_note(run.state.escalation_detail)
                raise
            finally:
                self.assertEqual(serial.call_args_list[0].args[2], "implement")
                self.assertTrue(all(call.args[2] == "review-1-combine" for call in serial.call_args_list[1:]))

    def test_parallel_calls_get_scoped_evidence_and_separate_receipt_rows(self):
        with self.assertRaises(fixture.ReachedCommit):
            self.run_phase()
        supervisor = self.phase_run.supervisor
        launches = [json.loads(path.read_text()) for path in supervisor.root.glob("started-*")]
        self.assertEqual(len(launches), 3)
        for key in ("workspace", "temp", "output"):
            self.assertEqual(len({entry[key] for entry in launches}), 3)
        self.assertFalse(any(Path(entry["workspace"]).exists() for entry in launches))
        records = phase_records(supervisor.control_root, 1)
        self.assertEqual(len(records), 4)
        self.assertTrue(all(record["footer"] and not record["problem"] for record in records))
        manifest = build_manifest(supervisor.control_root, self.phase_run.config, phase=1, code_commit="commit",
                                  tree_hash="tree", base_sha=self.phase_run.state.base_sha, governance_sha="gov",
                                  attempt=1, previous=None, flags=[], ledger=supervisor.budget._entries())
        rows = manifest["attempts"][0]["operations"]
        self.assertEqual({row["assignment"]: row["ledger_usd"] for row in rows if "assignment" in row},
                         {"specialist:python": 2, "specialist:generator": 2, "generalist": 1})
        self.assertEqual(len({row["operation"] for row in rows}), 4)
        combining = next(row for row in rows if "-combine:" in row["operation"])
        self.assertEqual(combining["ledger_usd"], 2)
        artifacts = manifest["artifacts"]
        self.assertTrue(any(item["kind"] == "review_combine" and item["verdict"] == "PASS"
                            for item in artifacts))
        python_row = next(row for row in rows if row["assignment"] == "specialist:python")
        self.assertEqual([skill["name"] for skill in python_row["skills"]], ["python-review"])

    def test_short_budget_launches_nothing(self):
        supervisor = self.phase_run.supervisor
        supervisor.budget.daily_limit = 6
        with self.assertRaisesRegex(HumanEscalation, "DAILY_BUDGET_UNAVAILABLE"):
            self.run_phase()
        self.assertEqual(supervisor.budget._entries(), [])
        self.assertEqual(phase_records(supervisor.control_root, 1), [])
        self.assertFalse(any(operation.kind.startswith("review") for operation in self.phase_run.state.operations.values()))
        self.assertFalse(list(supervisor.root.glob("started-*")))

    def test_overlap_merges_findings_and_keeps_both_authors(self):
        supervisor = self.phase_run.supervisor
        (supervisor.root / "file-findings").touch()
        with self.assertRaisesRegex(HumanEscalation, "REVIEW_BLOCKED"):
            self.run_phase()
        findings = list(self.phase_run.state.findings.values())
        self.assertEqual({item["specialist"] for item in findings}, {"python", "generator"})
        self.assertEqual(len({item["id"] for item in findings}), 2)
        report = json.loads((supervisor.control_root / "artifacts" / "phase-1" / "REVIEW_RESULT-1.json").read_text())
        self.assertEqual(report["verdict"], "HUMAN_ESCALATION")
        self.assertEqual(len(report["findings"]), 1)
        self.assertEqual(report["findings"][0]["specialists"], ["generator", "python"])
        self.assertEqual(report["merges"][0]["claim_key"], "bad_output")

    def test_another_reviewer_cannot_cover_a_missing_assignment(self):
        supervisor = self.phase_run.supervisor
        (supervisor.root / "misroute-coverage").touch()
        with self.assertRaisesRegex(HumanEscalation, "REVIEW_FORMAT_ATTEMPTS_EXHAUSTED"):
            self.run_phase()
        self.assertEqual(self.phase_run.state.findings, {})
