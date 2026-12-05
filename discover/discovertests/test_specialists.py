from __future__ import annotations

import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from buildctl.supervisor.phases import load_config
from buildctl_discover.finalize import finalize
from buildctl_discover.record import BUILTIN_BASE
from buildctl_discover.render import ROADMAP, digest, read_proposal, render
from buildctl_discover.server import Server

from tests.helpers import repository

from .fakes import reviewer
from .helpers import OPERATOR, OWNER, relay_session, session


class Specialists(unittest.TestCase):
    def setUp(self):
        temporary, self.repo = repository()
        self.addCleanup(temporary.cleanup)
        base = deepcopy(BUILTIN_BASE)
        base["limits"]["max_specialists_per_phase"] = 2
        base["operation_cost_usd"].update(review_specialist=3, review_combine=2, implement_brief=1.25)
        base["skills"] = {"console": {}}
        skill = self.repo / "skills/console/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: console\ndescription: Review the console.\n---\n\nCheck keyboard access.\n")
        temporary, self.session = session(base, self.repo)
        self.addCleanup(temporary.cleanup)
        self.server = Server(self.session, self.repo, OWNER, runner=reviewer())
        self.call("set_thesis", text="Operators can see failed deliveries.")
        decision = self.call("record_decision", text="The console shows failed deliveries.")["id"]
        self.phase = self.call("propose_phase", name="Console", objective="Show failed deliveries.",
                               implements=[decision], outcome="Operators can see failures.",
                               acceptance={"required_files": {"add": ["src/console.py"]}})["id"]
        self.call("set_milestones", milestones={"mvp": self.phase}, checkpoints_before=[],
                  mvp_completion=self.phase)

    def call(self, tool, *, error=None, **arguments):
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": tool, "arguments": arguments}}
        result = self.server.handle(request)["result"]
        content = result["content"][0]["text"]
        self.assertEqual(result["isError"], error is not None, content)
        if error is not None:
            self.assertIn(error, content)
            return None
        return json.loads(content)

    def propose(self, name="frontend", **changes):
        entry = {"name": name, "paths": ["src/**"], "skills": [], "reviewer_only": False,
                 "reason": "src/ holds the console.", "brief": "# Console\n\nCheck keyboard access."}
        return self.call("propose_specialist", **(entry | changes))

    def pick(self, *names, reason="This phase edits the console.", error=None):
        return self.call("set_phase_specialists", phase_id=self.phase,
                         picks=[{"name": name, "reason": reason} for name in names], error=error)

    def proposal(self):
        return read_proposal(self.session.proposal_dir)

    def test_edits_and_removals_update_proposal_and_picks(self):
        original = self.proposal()
        self.propose()
        self.propose("tests", reviewer_only=True, paths=["tests/**"])
        self.pick("frontend", "tests")
        self.assertIn(b"$9.25", self.proposal()[ROADMAP])
        self.propose(reviewer_only=True, brief="Check focus order.")
        self.pick("frontend", reason="This phase adds keyboard controls.")
        self.assertIn(b"$5.00", self.proposal()[ROADMAP])
        self.assertIn(b"This phase adds keyboard controls.", self.proposal()[ROADMAP])
        self.assertEqual(self.proposal()["prompts/specialists/frontend.md"], b"Check focus order.\n")
        self.pick()
        self.assertIn(b"$0.00", self.proposal()[ROADMAP])
        self.pick("frontend")
        self.call("remove_specialist", name="frontend")
        self.assertNotIn("specialists", self.session.state().phase(self.phase))
        self.assertNotIn("prompts/specialists/frontend.md", self.proposal())
        self.call("remove_specialist", name="tests")
        self.assertEqual(self.proposal(), original)

    def test_invalid_tool_calls_leave_the_record_unchanged(self):
        for name in ("frontend", "data", "tests"):
            self.propose(name)
        sequence = self.session.state().sequence
        self.pick("missing", error="unknown specialist")
        self.pick("frontend", reason=" ", error="pick reason must be non-empty")
        self.pick("frontend", "frontend", error="picked more than once")
        self.pick("frontend", "data", "tests", error="at most 2")
        self.propose("../escape", error="specialist names")
        self.assertEqual(self.session.state().sequence, sequence)

    def test_finalize_writes_kernel_config_and_brief(self):
        self.propose(skills=["console"])
        self.pick("frontend")
        self.call("request_review")
        proposal = self.proposal()
        with patch.dict("os.environ", {"BUILDCTL_STATE_DIR": str(self.session.directory / "buildctl")}):
            result = finalize(self.session, self.repo, digest(proposal)[:8], OPERATOR)
        config = load_config(self.repo / "build.yaml")
        self.assertEqual(config["specialists"], {"frontend": {
            "paths": ["src/**"], "skills": ["console"], "reviewer_only": False,
            "reason": "src/ holds the console.", "brief": "prompts/specialists/frontend.md",
        }})
        self.assertEqual(config["phases"][0]["specialists"], [
            {"name": "frontend", "reason": "This phase edits the console."},
        ])
        self.assertEqual({file: (self.repo / file).read_bytes() for file in result["files"]}, proposal)

    def test_interview_includes_all_packaged_templates(self):
        request = {"jsonrpc": "2.0", "id": 1, "method": "prompts/get",
                   "params": {"name": "discovery_interview"}}
        guide = self.server.handle(request)["result"]["messages"][0]["content"]["text"]
        for title in ("Frontend", "Data", "Security", "Tests"):
            self.assertIn(f"### {title} brief", guide)

    def test_legacy_proposal_bytes(self):
        temporary, legacy, _ = relay_session()
        self.addCleanup(temporary.cleanup)
        # Digest from the pre-specialist renderer, covering all paths and file contents.
        self.assertEqual(digest(render(legacy.state())),
                         "677995e8ad1069584e948a83d50b5189ba4e0a35da7500667d49e72d56292e82")
