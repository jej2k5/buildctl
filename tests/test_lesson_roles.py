import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from buildctl.supervisor.claude import ClaudeAdapter
from buildctl.supervisor.implement_brief import run_brief
from buildctl.supervisor.lesson_delivery import HEADING
from buildctl.supervisor.lesson_files import new_lesson
from buildctl.supervisor.trust import TrustStore
from buildctl_discover.record import BUILTIN_BASE, Identity, Session
from buildctl_discover.render import render
from buildctl_discover.server import Server
from tests.helpers import git
from tests.test_protocol_ownership import EVIDENCE, config_with


class LessonRoleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Path(directory.name)
        self.repo = self.workspace / "project"
        self.repo.mkdir()
        (self.repo / "main.py").touch()
        self.operator = Identity("Operator", "operator")

    def lesson(self, ident, roles, *, paths=("main.py",), languages=("python",), body=None):
        folder = self.repo / "lessons"
        if ident.startswith("S-"):
            folder /= "shared"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{ident}.md"
        lesson = new_lesson(path, id=ident, kind="practice", status="active",
                            title=f"Title {ident}", check=f"Check {ident}.", roles=roles,
                            languages=languages, paths=paths, decided="2026-12-01",
                            body=body or f"Body {ident}.", decided_by="Operator")
        path.write_bytes(lesson.raw)

    def discovery(self, base=None, *, name="draft"):
        session = Session(self.workspace / name)
        session.start(self.repo, base or BUILTIN_BASE, self.operator)
        return session

    def guide(self, session):
        response = Server(session, self.repo, self.operator).handle(
            {"jsonrpc": "2.0", "id": 1, "method": "prompts/get",
             "params": {"name": "discovery_interview"}})
        return response["result"]["messages"][0]["content"]["text"]

    def review_setup(self):
        config = config_with()
        config["roles"]["reviewer"]["context_documents"] = ["governance.md"]
        (self.repo / "governance.md").write_text("Pinned governance text.")
        phase = SimpleNamespace(number=1, prompt=self.repo / "phase.md",
                                allowed_paths=("main.py", "other.py", "*.rs"))
        phase.prompt.write_text("Pinned phase rules.")
        runner = Mock(config=config, context=SimpleNamespace(workspace=self.repo))
        evidence = {**EVIDENCE, "coverage": [{"path": "main.py"}],
                    "review_assignment": "specialist:data", "specialist_brief": "Pinned specialist brief."}
        return runner, phase, evidence

    def test_governance_order_in_discovery_prompt(self):
        baseline = self.guide(self.discovery(name="baseline"))
        self.lesson("L-1", ("discover",))
        self.lesson("L-2", ("reviewer",))
        self.lesson("L-3", ("discover",), languages=("rust",))
        prompt = self.guide(self.discovery())
        self.assertTrue(prompt.startswith(baseline))
        self.assertIn("## Lessons cannot widen allowed paths or loosen any rule", prompt)
        self.assertIn("Body L-1.", prompt)
        self.assertNotIn("Body L-2.", prompt)
        self.assertNotIn("Body L-3.", prompt)

    def test_discovery_provenance_uses_session_copy(self):
        self.lesson("L-1", ("discover",))
        session = self.discovery()
        (self.repo / "lessons/L-1.md").unlink()
        self.assertIn("Body L-1.", self.guide(session))
        record = json.loads(render(session.state())["docs/DISCOVERY_PROVENANCE.json"])
        self.assertEqual(record, {"lessons": {"delivered": ["L-1"], "omitted": []}})

    def test_discovery_uses_only_the_configured_shared_copy(self):
        self.lesson("S-sample-1", ("discover",))
        pin = {"source": "../shared", "commit": "a" * 40}
        (self.repo / "lessons/shared/source.json").write_text(json.dumps(pin))
        matching = self.discovery({**BUILTIN_BASE, "lessons": {"shared": pin}}, name="matching")
        self.assertIn("Body S-sample-1.", self.guide(matching))
        self.assertEqual(matching.state().lessons["receipt"]["delivered"], ["S-sample-1"])
        off_pin = self.discovery()
        self.assertNotIn("Body S-sample-1.", self.guide(off_pin))
        self.assertEqual(off_pin.state().lessons["receipt"]["shared_copy"], "off_pin")

    def test_discovery_unchanged_without_matching_lessons(self):
        empty = self.discovery(name="empty")
        self.assertNotIn("Lessons cannot widen", self.guide(empty))
        self.assertNotIn("docs/DISCOVERY_PROVENANCE.json", render(empty.state()))
        self.lesson("L-1", ("discover",), paths=("unrelated/",))
        scoped = self.discovery()
        self.assertEqual(self.guide(empty), self.guide(scoped))
        self.assertEqual(render(empty.state()), render(scoped.state()))

    def test_amendment_uses_lessons_from_trust_snapshot(self):
        self.lesson("L-1", ("discover",))
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.name", "Test Operator")
        git(self.repo, "config", "user.email", "operator@example.invalid")
        prompt = self.repo / "prompts/phase.md"
        prompt.parent.mkdir()
        prompt.write_text("Finish the project.")
        roles = {role: {**config, "auth_mode": "none", "command": [sys.executable, "{prompt}"]}
                 for role, config in BUILTIN_BASE["roles"].items()}
        roadmap = {**BUILTIN_BASE, "roles": roles,
                   "checkpoints": {"before_phases": [], "mvp_completion": 0},
                   "phases": [{"number": 0, "name": "Finish", "prompt": "prompts/phase.md"}]}
        (self.repo / "build.yaml").write_text(json.dumps(roadmap))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "Pin discovery lessons")
        commit = git(self.repo, "rev-parse", "HEAD")
        control = self.workspace / "control"
        with patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(control)}):
            TrustStore(self.repo, control).initialize(commit, commit)
            self.lesson("L-2", ("discover",))
            session = Session(self.workspace / "amendment")
            session.start(self.repo, {}, self.operator, amend=True)
        prompt_text = self.guide(session)
        self.assertIn("Body L-1.", prompt_text)
        self.assertNotIn("Body L-2.", prompt_text)
        state = session.state()
        pin = state.amendment["pin"][:12]
        receipt = json.loads(render(state)[f"docs/DISCOVERY_PROVENANCE-{pin}.json"])
        self.assertEqual(receipt["lessons"]["delivered"], ["L-1"])

    def test_other_specialist_and_unrouted_lessons_stay_out(self):
        self.lesson("L-1", ("specialist:data",))
        self.lesson("L-2", ("reviewer",))
        self.lesson("L-3", ("specialist:frontend",))
        self.lesson("L-4", ("reviewer",), paths=("other.py",))
        self.lesson("L-5", ("reviewer",), languages=("rust",))
        runner, phase, evidence = self.review_setup()
        adapter = ClaudeAdapter(runner, self.repo)
        adapter.review(phase, evidence, {}, self.repo / "review.json", 10)
        prompt = runner.run.call_args.args[1]
        self.assertLess(prompt.index("Pinned governance text."), prompt.index(HEADING))
        self.assertLess(prompt.index("Pinned specialist brief."), prompt.index(HEADING))
        self.assertIn("Check L-1.", prompt)
        self.assertIn("Check L-2.", prompt)
        for ident in ("L-3", "L-4", "L-5"):
            self.assertNotIn(f"Check {ident}.", prompt)
        receipt = runner.run.call_args.kwargs["lessons"].receipt()
        self.assertEqual(receipt, {"delivered": ["L-1", "L-2"], "omitted": []})

    def test_brief_uses_one_cap_and_receipt_for_both_roles(self):
        self.lesson("L-1", ("specialist:data",), body="Long advice. " * 100)
        self.lesson("L-2", ("reviewer",))
        self.lesson("L-3", ("specialist:frontend",))
        self.lesson("L-4", ("reviewer",), paths=("other.py",))
        runner, phase, _ = self.review_setup()
        runner.config["limits"] = {"max_lesson_chars": 400}
        runner.run.return_value = {"brief": "Short advice."}
        (self.repo / "brief.md").write_text("Pinned brief instructions.")
        run_brief(runner, self.repo, phase, "data", {"paths": ["main.py"], "brief": "brief.md"},
                  self.repo / "brief.json", 10)
        prompt = runner.run.call_args.args[1]
        delivery = runner.run.call_args.kwargs["lessons"]
        self.assertLess(prompt.index("Pinned governance text."), prompt.index(HEADING))
        self.assertIn("Check L-2.", prompt)
        self.assertNotIn("Check L-4.", prompt)
        self.assertNotIn("Body L-3.", prompt)
        self.assertLessEqual(len(delivery.text), 400)
        self.assertEqual(delivery.receipt(), {"delivered": ["L-2"], "omitted": ["L-1"]})
        runner.config["limits"]["max_lesson_chars"] = 6000
        run_brief(runner, self.repo, phase, "data", {"paths": ["main.py"], "brief": "brief.md"},
                  self.repo / "brief.json", 10)
        prompt = runner.run.call_args.args[1]
        self.assertIn("Title L-1", prompt)
        self.assertIn("Check L-2.", prompt)
