import json
import sys
import unittest
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation
from buildctl.supervisor.budget import BudgetLedger
from buildctl.supervisor.evidence import EvidenceStore, build_manifest, phase_records
from buildctl.supervisor.implement_brief import BRIEF_CHARACTER_LIMIT
from tests import test_generated_review as fixture


FAKE_CODEX = """
import json
import sys
from pathlib import Path

prompt = sys.stdin.read()
if "Short advice for the implementer" in prompt:
    assert "features.multi_agent=false" in sys.argv
    assert 'label="phase_prompt"' in prompt
    assert "Pinned advice" in prompt
    body = "Small tests" if "backend" in prompt else "x" * 3000
    result = {"brief": body}
else:
    result = {"status": "complete", "summary": "Done", "tests": [], "files_changed": [],
              "risks": [], "architecture_questions": []}
Path(sys.argv[sys.argv.index("-o") + 1]).write_text(json.dumps(result))
print(json.dumps({"type": "turn.completed"}))
"""


class ImplementerBriefTests(unittest.TestCase):
    def setUp(self):
        run = fixture.GeneratedReviewTests()
        self.addCleanup(run.doCleanups)
        run.setUp()
        self.phase_run = run
        self.supervisor = supervisor = run.supervisor
        supervisor._heartbeat = None
        supervisor.evidence = EvidenceStore(supervisor.control_root)
        executable = supervisor.root / "codex"
        executable.write_text(f"#!{sys.executable}\n" + FAKE_CODEX)
        executable.chmod(0o700)
        pinned = supervisor.snapshot / "prompts" / "specialists" / "brief.md"
        pinned.parent.mkdir(parents=True)
        pinned.write_text("Pinned advice")
        run.config["specialists"] = {
            name: {"paths": ["output.txt"], "brief": "prompts/specialists/brief.md",
                   "reviewer_only": name == "reviewer"}
            for name in ("frontend", "reviewer", "backend")
        }
        run.config["roles"]["implementer"] = {
            "command": [str(executable), "exec", "--json", "-o", "{output}", "{prompt}"],
            "network": False, "auth_mode": "none"
        }
        run.config["operation_cost_usd"] = {"implementation": 1, "implement_brief": 2}
        supervisor.budget = BudgetLedger(supervisor.control_root, 5)
        run.phase.specialists = ("frontend", "reviewer", "backend")

    def run_implementation(self):
        run = self.phase_run
        with patch.object(self.supervisor, "_consume_interactive_debate_if_ready",
                          side_effect=fixture.ReachedCommit):
            with self.assertRaises(fixture.ReachedCommit):
                self.supervisor._run_phase(run.state, run.phase)

    def test_briefs_are_read_only_reserved_together_and_passed_to_implementer(self):
        launches = []

        def command(argv, context):
            providers = [row["provider"] for row in self.supervisor.budget._entries()]
            launches.append((context.read_only_workspace, providers))
            return argv

        with patch.object(self.supervisor.backend, "command", side_effect=command):
            self.run_implementation()
            self.run_implementation()
        self.assertEqual(launches, [
            (True, ["implement_brief", "implement_brief"]),
            (True, ["implement_brief", "implement_brief"]),
            (False, ["implement_brief", "implement_brief", "implementation"]),
        ])
        control = self.supervisor.control_root
        records = {row["header"]["operation"]: row for row in phase_records(control, 1)}
        prompt = next(row["text"] for row in records["phase-1:implement:1"]["rows"]
                      if row["stream"] == "prompt")
        self.assertIn('label="phase_prompt"', prompt)
        self.assertIn('label="implement_brief:frontend"', prompt)
        self.assertIn('label="implement_brief:backend"', prompt)
        self.assertIn("Small tests", prompt)
        self.assertIn("x" * BRIEF_CHARACTER_LIMIT, prompt)
        self.assertNotIn("x" * (BRIEF_CHARACTER_LIMIT + 1), prompt)
        self.assertNotIn("implement_brief:reviewer", prompt)
        receipt = build_manifest(control, self.phase_run.config, phase=1, code_commit="code", tree_hash="tree",
                                 base_sha="base", governance_sha="gov", attempt=1, previous=None,
                                 flags=[], ledger=self.supervisor.budget._entries())
        briefs = {row["specialist"]: row for row in receipt["artifacts"] if row["kind"] == "implement_brief"}
        self.assertEqual({name: row["truncated"] for name, row in briefs.items()},
                         {"frontend": True, "backend": False})
        content = json.loads((control / "artifacts" / "phase-1" / briefs["frontend"]["file"]).read_text())
        self.assertEqual(len(content["brief"]), BRIEF_CHARACTER_LIMIT)
        calls = {row["assignment"]: row["ledger_usd"] for row in receipt["attempts"][0]["operations"]
                 if "assignment" in row}
        self.assertEqual(calls, {"specialist:frontend": 2, "specialist:backend": 2})

    def test_short_budget_stops_before_any_brief(self):
        run = self.phase_run
        self.supervisor.budget.daily_limit = 3
        with patch.object(self.supervisor.backend, "command") as launch:
            with self.assertRaisesRegex(HumanEscalation, "DAILY_BUDGET_UNAVAILABLE"):
                self.supervisor._run_phase(run.state, run.phase)
        launch.assert_not_called()
        self.assertEqual(self.supervisor.budget._entries(), [])
        self.assertEqual(run.state.operations, {})

    def test_no_picks_launches_only_the_implementer(self):
        self.check_no_briefs(())

    def test_review_only_picks_launch_only_the_implementer(self):
        self.check_no_briefs(("reviewer",))

    def check_no_briefs(self, picks):
        run = self.phase_run
        run.phase.specialists = picks
        self.run_implementation()
        self.assertEqual(list(run.state.operations), ["phase-1:implement:1"])
        self.assertEqual([row["provider"] for row in self.supervisor.budget._entries()], ["implementation"])
