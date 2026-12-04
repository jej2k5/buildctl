"""Both consoles read the same specialist plan, receipts and spending grant."""
import asyncio
import json
import shutil
import subprocess
import unittest
from unittest.mock import patch

from buildctl.supervisor.budget import BudgetLedger
from buildctl.supervisor.evidence import AgentRecord, EvidenceBranch
from buildctl.supervisor.state import ExtraAttemptGrant, Operation, StateStore, now
from buildctl.supervisor.usage import UsageLog
from buildctl_ui.actions import Build, Refused
from buildctl_ui.demo import build_temporary
from buildctl_ui.server import WEB
from buildctl_ui.words import ACTIVITY_WORDS, HEARTBEAT_WORDS, PHASE_DETAIL_WORDS


class SpecialistViews(unittest.TestCase):
    def setUp(self):
        repo, control = build_temporary("fresh")
        self.addCleanup(shutil.rmtree, repo.parent)
        self.build = Build.open(repo, control)
        self.store = StateStore(control)

    def install_specialist(self):
        repo, control = self.build.repo, self.build.control_root
        brief = "prompts/specialists/delivery.md"
        (repo / brief).parent.mkdir()
        (repo / brief).write_text("Read webhook delivery before changes ship.")
        config_path = repo / "build.yaml"
        config = json.loads(config_path.read_text())
        config["specialists"] = {"delivery": {"paths": ["src/**"], "brief": brief, "reason": "Owns webhook delivery"}}
        config["phases"][0]["specialists"] = [{"name": "delivery", "reason": "Checks dispatch"}]
        config["operation_cost_usd"].update(review_specialist=2, review_combine=2, implement_brief=1)
        config["limits"]["max_phase_cost_usd"] = 8
        config_path.write_text(json.dumps(config))
        self.store.directory.joinpath("trust.json").unlink(missing_ok=True)

        state = self.store.load()
        state.current_phase, state.status = 0, "human_escalation"
        state.phase_attempts["0"] = 1
        state.escalation_code = "PHASE_COST_LIMIT"
        state.escalation_detail = "The next reservation needs $10.00."
        state.extra_attempt_grant = ExtraAttemptGrant(0, state.escalation_code, state.generation, "fixture-grant")
        state.phase_cost_grants["0"] = [1]
        folder = control / "artifacts" / "phase-0"
        folder.mkdir(parents=True)
        ledger = BudgetLedger(control, 100)
        usage = UsageLog(ledger)
        for kind, cli, report in (
            ("review-1-assignment-1", "claude", {"reported_cost_usd": 3.5}),
            ("review-2-combine", "codex", {"input_tokens": 200, "output_tokens": 10}),
        ):
            identity = f"phase-0:{kind}:1"
            state.operations[identity] = Operation(identity, kind, 0, "completed", started_at=now(), completed_at=now())
            ledger.reserve("review", 0, identity, 2)
            output = folder / kind
            usage.operations[output] = (0, identity)
            usage.append(output, "reviewer", cli, report)
        self.store.save(state)
        record = AgentRecord(control / "records/phase-0/delivery.1.jsonl", {
            "operation": "phase-0:review-1-assignment-1:1", "attempt": 1, "role": "reviewer",
            "assignment": "specialist:delivery", "cli": "claude", "started_at": now(),
        })
        record.abandon()
        (folder / "REVIEW_ROUTING-1-2.json").write_text(json.dumps({
            "attempt": 1, "review": 2, "routing": {"src/delivery.py": ["specialist:delivery", "generalist"]},
            "assignments": {"specialist:delivery": {"status": "carried_over", "source_review": 1}},
        }))
        (folder / "REVIEW_RESULT-2.json").write_text(json.dumps({"verdict": "REMEDIATE", "findings": [
            {"severity": "HIGH", "path": "src/delivery.py", "claim": "Retry can drop deliveries",
             "kind": "correctness", "specialist": "delivery"},
        ]}))

    def test_legacy_model_has_no_specialist_content(self):
        model = self.build.model()
        self.assertNotIn("specialists", model["plan"])
        self.assertFalse(any("spending" in p or "review_routing" in p for p in model["phases"]))

    def test_model_and_grant_use_recorded_values(self):
        self.install_specialist()
        model = self.build.model()
        phase = model["phases"][0]
        self.assertEqual(phase["specialists"], [{"name": "delivery", "reason": "Checks dispatch"}])
        self.assertIn("Read webhook delivery", model["plan"]["specialists"][0]["brief_text"])
        self.assertEqual(phase["review_routing"]["files"], {"src/delivery.py": ["delivery", "Generalist"]})
        self.assertEqual(phase["review_routing"]["carried"], [{"reviewer": "delivery", "from_review": 1}])
        self.assertEqual(phase["spending"], {"total": "$5.50", "limit": "$9.00", "left": "$3.50", "granted": "$1.00"})
        first, second = phase["operations"]
        self.assertEqual((first["label"], first["cost"]), ("delivery · review 1",
                                                              {"flat": "$2.00", "reported": "Agent says $3.50"}))
        self.assertEqual(second["cost"]["reported"], "Agent says 200 input, 10 output tokens")
        self.assertEqual(self.build.activity(0)["rows"][0]["agent_label"], "delivery")
        generation = model["state"]["generation"]
        grant = next(lever for lever in model["levers"] if lever["action"] == "grant")
        self.assertTrue(grant["enabled"])
        with patch.object(Build, "_run") as run:
            with self.assertRaises(Refused):
                self.build.pull("grant", generation=generation, confirm="0")
            with self.assertRaises(Refused):
                self.build.pull("grant", generation=generation - 1, confirm="2.25")
            run.assert_not_called()
            self.build.pull("grant", generation=generation, confirm="2.25")
            run.assert_called_once_with(["retry", "--nonce", "fixture-grant", "--extra-phase-cost-usd", "2.25"],
                                        detached=False)

    def test_receipt_still_shows_call_usage_after_records_are_removed(self):
        self.install_specialist()
        repo, control = self.build.repo, self.build.control_root
        for key, value in (("user.name", "Receipt fixture"), ("user.email", "fixture@example.invalid")):
            subprocess.run(["git", "-C", str(repo), "config", "--local", key, value], check=True)
        head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        EvidenceBranch(repo).append({
            "phase": 0, "code_commit": head, "previous_manifest_sha256": None,
            "attempts": [{"attempt": 1, "operations": [{
                "operation": "phase-0:review-1-assignment-1:1", "assignment": "specialist:delivery",
                "ledger_usd": 2, "reported_usage": {"reported_cost_usd": 3.5},
            }]}],
            "artifacts": [{"kind": "review_routing", "attempt": 1, "review": 2,
                           "routing": {"src/delivery.py": ["specialist:delivery"]}}],
        }, control / "scratch")
        (control / "usage.jsonl").unlink()
        shutil.rmtree(control / "records")
        (control / "artifacts/phase-0/REVIEW_ROUTING-1-2.json").unlink()
        phase = self.build.model()["phases"][0]
        self.assertEqual(phase["review_routing"]["files"], {"src/delivery.py": ["delivery"]})
        self.assertEqual(phase["operations"][0]["cost"]["reported"], "Agent says $3.50")

    @unittest.skipUnless(shutil.which("node"), "Node is needed to render the browser templates")
    def test_web_renders_specialist_and_legacy_phases(self):
        legacy = self.build.model()
        self.install_specialist()
        model = self.build.model()
        feed = self.build.activity(0)
        source = (WEB / "app.js").read_text().split("// ---------- start ----------")[0]
        prelude = "const document = {addEventListener() {}, querySelector() { return null; }}; const window = {addEventListener() {}};\n"
        for key, value in {"ACTIVITY_WORDS": ACTIVITY_WORDS, "PHASE_DETAIL_WORDS": PHASE_DETAIL_WORDS,
                           "HEARTBEAT_WORDS": HEARTBEAT_WORDS, "model": model, "legacy": legacy, "feed": feed}.items():
            prelude += f"const {key} = {json.dumps(value)};\n"
        script = r"""
const assert = require("node:assert/strict");
S.model = model;
S.route = {arg: 0};
S.activity = {phase: 0, ...feed};
S.newActivityRows = new Set();
const phase = model.phases[0];
assert.match(viewPlan(model), /Checks dispatch/);
assert.match(viewPlan(model), /Read webhook delivery/);
assert.match(viewPhases(model), /Review routing/);
assert.match(routingPanel(phase.review_routing), /src\/delivery.py/);
assert.match(activityPanel(model, 0), /<td>delivery<\/td>/);
assert.match(findingsPanel(model), /correctness · delivery/);
assert.match(operationsPanel(phase), /Combining review 2/);
assert.match(operationsPanel(phase), /Agent says \$3.50/);
assert.match(operationsPanel(phase), /carried from review 1/);
assert.match(viewStop(model), /Approve more spending/);
assert.match(viewStop(model), /\$9.00/);
assert.doesNotMatch(viewPlan(legacy), /Specialist roster/);
assert.doesNotMatch(operationsPanel(legacy.phases[0]), /Flat charge/);
"""
        result = subprocess.run(["node", "-"], input=prelude + source + script,
                                text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_terminal_at_80_columns(self):
        from buildctl_ui.tui import BuildctlTUI, ReadOnlyPane

        self.install_specialist()

        async def drive():
            app = BuildctlTUI(self.build)
            async with app.run_test(size=(80, 30)) as pilot:
                plan = app.query_one("#plan-view")
                for _ in range(60):
                    if plan.query("#specialist-brief-0"):
                        break
                    await pilot.pause(0.05)
                await pilot.press("1")
                self.assertIn("Checks dispatch", str(plan.query("Static")[0].render()))
                plan.query_one("#specialist-brief-0").press()
                await pilot.pause()
                self.assertIsInstance(app.screen, ReadOnlyPane)
                self.assertIn("Read webhook delivery", str(app.screen.query_one("#record-text").render()))
                await pilot.press("escape", "4")
                await pilot.pause()
                app.show_phase(0)
                for selector, expected in (
                    ("#phase-detail", "delivery carried from review 1"), ("#phase-detail", "$3.50"),
                    ("#phase-calls", "Flat charge $2.00"), ("#phase-findings", "src/delivery.py · delivery"),
                ):
                    widget = app.query_one(selector)
                    self.assertIn(expected, str(widget.render()))
                    self.assertLessEqual(widget.region.right, 80)
                feed = app.query_one("#activity-table")
                self.assertEqual(feed.get_row_at(0)[1].plain, "delivery")
                self.assertLessEqual(feed.virtual_size.width, feed.size.width)

        asyncio.run(drive())
