import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from buildctl.buildctl import HumanEscalation
from buildctl.supervisor.budget import BudgetLedger
from buildctl.supervisor.evidence import EvidenceStore, build_manifest
from buildctl.supervisor.phases import ConfigurationError, validate_config
from buildctl.supervisor.usage import UsageLog
from tests import test_generated_review as fixture
from tests.test_kernel_trust import CONFIG, governed_repository


FAKE_REVIEWER = r"""
import json
import os
import sys
from pathlib import Path

root = Path(sys.argv[1])
round_number = 2 if (root / "fixed").exists() else 1
prompt = sys.stdin.buffer.read()
binding = json.JSONDecoder().raw_decode(prompt.decode().split("TRUSTED DELTA BINDING\n", 1)[1])[0]
coverage = [{**{k: item[k] for k in ("path", "digest", "change_type")},
             "disposition": item.get("disposition", "clear"), "finding_refs": [], "unreviewed": False}
            for item in binding["coverage_obligations"]]
combining = b'label="partial_reviews"' in prompt
scoped = b"Review only the paths in coverage_obligations." in prompt
label = Path.cwd().name if scoped else ("combine" if combining else "generalist")
(root / f"seen-{round_number}-{label}").write_bytes(prompt)
(root / f"cache-{round_number}-{label}").write_text(os.getenv("DISABLE_PROMPT_CACHING", "absent"))
findings = []
for item in coverage:
    if item["path"] == "block.py" and not combining:
        findings.append({"id": "one", "path": item["path"], "line": 1, "claim_key": "example",
                         "claim": "The change needs a fix.", "kind": "correctness",
                         "rationale": "The test asks for a second review.", "required_change": "Fix the change.",
                         "evidence_digest": item["digest"], "violated_invariant": "example",
                         "status": "open" if round_number == 1 else "resolved",
                         "treatment": "fix", "severity": "HIGH"})
        item.update(disposition="finding_refs", finding_refs=["one"])
keys = ("protocol_version", "governance_sha", "snapshot_digest", "base_sha", "phase",
        "delta_id", "evidence_digest", "reviewer")
report = {key: binding[key] for key in keys}
report.update(schema_version=2, attempt=round_number, coverage=coverage, findings=findings,
              verdict="REMEDIATE" if round_number == 1 and (combining or findings) else "PASS")
print(json.dumps({"type": "result", "result": json.dumps(report)}))
"""


class ReviewReuseTests(unittest.TestCase):
    def setUp(self):
        run = fixture.GeneratedReviewTests()
        self.addCleanup(run.doCleanups)
        run.setUp()
        self.phase_run = run
        self.supervisor = supervisor = run.supervisor
        self.repo = supervisor.root
        self.artifacts = supervisor.control_root / "artifacts" / "phase-1"
        executable = self.repo / "claude"
        executable.write_text(f"#!{sys.executable}\n" + FAKE_REVIEWER)
        executable.chmod(0o700)
        for path in ("block.py", "keep.py"):
            (run.workspace / path).write_text("value = 1\n")
        run.phase.allowed_paths += ("block.py", "keep.py")
        run.phase.max_remediation_attempts = 1
        run.phase.specialists = ("changed", "blocked", "stable")
        run.config["specialists"] = {}
        for name, file in zip(run.phase.specialists, ("generate.py", "block.py", "keep.py")):
            brief = self.repo / f"{name}.md"
            brief.write_text(f"Check {file}.\n")
            run.config["specialists"][name] = {"paths": [file], "brief": brief.name, "reviewer_only": True}
        run.config["roles"]["reviewer"].update(
            command=[str(executable), str(self.repo), "{prompt}"],
            network=False, auth_mode="none",
        )
        run.config["limits"].update(max_semantic_review_attempts=2, max_review_format_attempts=1)
        run.config["operation_cost_usd"] = {"review": 1, "review_specialist": 2, "review_combine": 3}
        supervisor.budget = BudgetLedger(supervisor.control_root, 20)
        supervisor.usage = UsageLog(supervisor.budget)
        supervisor.evidence = EvidenceStore(supervisor.control_root)

    def run_phase(self, fix=None):
        run = self.phase_run
        agent = self.supervisor._agent_operation

        def launch(state, phase, kind, *args, **kwargs):
            if kind.startswith("remediate-"):
                (self.repo / "fixed").touch()
                if fix:
                    fix()
                return {"status": "complete"}
            if kind == "implement":
                return {"status": "complete"}
            return agent(state, phase, kind, *args, **kwargs)

        with patch.object(self.supervisor, "_agent_operation", side_effect=launch), \
                patch.object(self.supervisor.git, "apply_and_commit", side_effect=fixture.ReachedCommit):
            self.supervisor._run_phase(run.state, run.phase)

    def test_retry_carries_unchanged_assignments_and_reruns_combiner(self):
        self.phase_run.config["roles"]["reviewer"]["disable_prompt_cache"] = True
        with self.assertRaises(fixture.ReachedCommit):
            self.run_phase(lambda: (self.phase_run.workspace / "generate.py").write_text(self.phase_run.source + "# fix\n"))
        self.assertEqual({p.name for p in self.repo.glob("seen-2-*")}, {"seen-2-1", "seen-2-2", "seen-2-combine"})
        prompts = [(self.repo / f"seen-1-{i}").read_bytes() for i in (1, 2, 3)]
        prefixes = {prompt.split(b'<UNTRUSTED_DATA_JSON_STRING label="specialist_brief"', 1)[0]
                    for prompt in prompts}
        self.assertEqual(len(prefixes), 1)
        prefix = prefixes.pop()
        self.assertLess(prefix.index(b'label="phase_prompt"'), prefix.index(b'label="review_outline"'))
        self.assertTrue(all(p.read_text() == "1" for p in self.repo.glob("cache-*")))
        usage = [json.loads(line) for line in self.supervisor.usage.path.read_text().splitlines()]
        self.assertCountEqual([row["prompt_bytes"] for row in usage],
                              [p.stat().st_size for p in self.repo.glob("seen-*")])
        manifest = build_manifest(self.supervisor.control_root, self.phase_run.config, phase=1, code_commit="commit",
                                  tree_hash="tree", base_sha=self.phase_run.state.base_sha, governance_sha="gov",
                                  attempt=1, previous=None, flags=[], ledger=self.supervisor.budget._entries())
        round_two = next(item for item in manifest["artifacts"]
                         if item["kind"] == "review_routing" and item["review"] == 2)
        rows = round_two["assignments"]
        self.assertEqual({name: (row["status"], row["source_review"]) for name, row in rows.items()},
                         {"specialist:changed": ("reviewed", 2), "specialist:blocked": ("reviewed", 2),
                          "specialist:stable": ("carried_over", 1), "generalist": ("carried_over", 1)})
        routing = json.loads((self.artifacts / "REVIEW_ROUTING-1-2.json").read_text())
        self.assertEqual(routing["coverage_gaps"], [])
        self.assertEqual(routing["review_estimate_usd"], 7)

    def test_rerouting_and_uncovered_changes_rerun_affected_assignments(self):
        roster = self.phase_run.config["specialists"]
        roster["changed"]["paths"].append("move-from.py")
        roster["stable"]["paths"].append("move-to.py")
        source = self.phase_run.workspace / "move-from.py"
        source.write_text("value = 1\n")
        self.phase_run.phase.allowed_paths += ("move-from.py", "move-to.py", "extra.txt")

        def fix():
            source.rename(source.with_name("move-to.py"))
            (self.phase_run.workspace / "extra.txt").write_text("New uncovered file.\n")

        with self.assertRaises(fixture.ReachedCommit):
            self.run_phase(fix)
        self.assertEqual({p.name for p in self.repo.glob("seen-2-*")},
                         {"seen-2-1", "seen-2-2", "seen-2-3", "seen-2-4", "seen-2-combine"})

    def test_no_picks_reruns_the_generalist_in_full(self):
        self.phase_run.phase.specialists = ()
        with self.assertRaises(fixture.ReachedCommit):
            self.run_phase()
        self.assertEqual({p.name for p in self.repo.glob("seen-*")}, {"seen-1-generalist", "seen-2-generalist"})
        self.assertEqual((self.repo / "cache-1-generalist").read_text(), "absent")
        self.assertIn(b'"path": "keep.py"', (self.repo / "seen-2-generalist").read_bytes())

    def test_estimate_in_status_when_phase_cap_stops_the_round(self):
        self.phase_run.config["limits"]["max_phase_cost_usd"] = 9
        with self.assertRaisesRegex(HumanEscalation, "PHASE_COST_LIMIT"):
            self.run_phase()
        self.assertFalse(list(self.repo.glob("seen-*")))
        self.assertEqual(self.supervisor.budget._entries(), [])
        self.assertEqual(self.supervisor.status()["review_estimate_usd"], 10)

    def test_cache_setting_refuses_unsupported_cli(self):
        directory = self.repo / "config-example"
        directory.mkdir()
        repo, _ = governed_repository(directory)
        config = copy.deepcopy(CONFIG)
        config["roles"]["reviewer"].update(command=["codex", "exec", "{prompt}"], disable_prompt_cache=True)
        with self.assertRaisesRegex(ConfigurationError, "Only Claude Code supports"):
            validate_config(config, repo)
