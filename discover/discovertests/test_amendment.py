from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from buildctl.supervisor.phases import load_config
from buildctl.supervisor.state import BuildState, StateStore
from buildctl.supervisor.trust import TrustStore
from buildctl_discover.__main__ import main
from buildctl_discover.record import BUILTIN_BASE, RecordError, Session
from buildctl_discover.render import digest, render, write_proposal
from buildctl_discover.review import request_review
from buildctl_discover.server import Server

from tests.helpers import git, repository

from .fakes import reviewer
from .helpers import OWNER


class Amendment(unittest.TestCase):
    completed = '{"number":2, "name":"Finished", "prompt":"prompts/finished.md"}'

    def setUp(self):
        temporary, self.repo = repository()
        self.addCleanup(temporary.cleanup)
        external = tempfile.TemporaryDirectory()
        self.addCleanup(external.cleanup)
        control = Path(external.name) / "build"
        self.enterContext(patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(control),
                                                "BUILDCTL_DISCOVER_STATE_DIR": str(Path(external.name) / "discovery")}))
        self.store = StateStore(control)
        self.trust = TrustStore(self.repo, control)
        self.session = Session.for_repo(self.repo)
        for path, body in {
            "prompts/finished.md": "The original completed prompt.\n",
            "prompts/later.md": "The original unrun prompt.\n",
            "docs/HANDOFF_PHASE_2.md": "## Known debt\n\nFixtures.\n\n## Next action\n\nAdd coverage.\n",
        }.items():
            target = self.repo / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body)
        roles = {role: {**cfg, "auth_mode": "none", "command": [sys.executable, "{prompt}"]}
                 for role, cfg in BUILTIN_BASE["roles"].items()}
        base = dict(BUILTIN_BASE, roles=roles, checkpoints={"before_phases": [7], "mvp_completion": 7},
                    milestones={"mvp": 7})
        self.roadmap = (json.dumps(base, indent=2)[:-2] + ',\n  "phases": [' + self.completed
                        + ', {"number":7,"name":"Later","prompt":"prompts/later.md"}]\n}\n')
        (self.repo / "build.yaml").write_text(self.roadmap)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "Pin the fixture roadmap")
        self.commit = git(self.repo, "rev-parse", "HEAD")
        self.trust.initialize(self.commit, self.commit)
        self.store.save(BuildState(completed_phases=[2]))

    def cli(self, *argv):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = main(["--repo", str(self.repo), "--as", "Ada", *argv])
        return code, output.getvalue()

    def start(self):
        code, output = self.cli("start", "--amend", "--specialist-costs", "2", "2", "1")
        self.assertEqual(code, 0, output)
        self.server = Server(self.session, self.repo, OWNER)

    def mcp(self, tool, **arguments):
        response = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": tool, "arguments": arguments}})
        self.assertFalse(response["result"]["isError"], response)
        return json.loads(response["result"]["content"][0]["text"])

    def test_reads_the_pin_and_completed_handoffs(self):
        (self.repo / "build.yaml").write_text("{}\n")
        self.start()
        self.assertEqual(self.mcp("read_trusted_roadmap")["build.yaml"], self.roadmap)
        handoffs = self.mcp("read_handoffs")["phases"]
        self.assertEqual([item["phase"] for item in handoffs], [2])
        self.assertIn("Fixtures.", handoffs[0]["handoffs"][0]["text"])
        self.assertIn("Add coverage.", handoffs[0]["handoffs"][0]["text"])

    def test_completed_phases_are_read_only(self):
        self.start()
        for operation in (
            lambda: self.session.revise_phase("PH-1", {"name": "Changed"}, OWNER),
            lambda: self.session.set_phase_specialists("PH-1", [], OWNER),
            lambda: self.session.withdraw_phase("PH-1", "Remove it", OWNER),
            lambda: self.session.reorder_phases(["PH-2", "PH-1"], OWNER),
        ):
            with self.assertRaisesRegex(RecordError, "Phase 2 .*is complete"):
                operation()

    def test_running_build_blocks_start_and_further_edits(self):
        state = self.store.load()
        state.status = "running"
        self.store.save(state)
        code, output = self.cli("start", "--amend")
        self.assertEqual(code, 2)
        self.assertIn("idle, paused, or waiting at a checkpoint", output)
        self.assertFalse(self.session.exists)
        state.status = "paused"
        self.store.save(state)
        self.start()
        state.status = "running"
        self.store.save(state)
        with self.assertRaisesRegex(RecordError, "idle, paused"):
            self.session.revise_phase("PH-2", {"name": "Changed"}, OWNER)

    def test_finalize_keeps_completed_phase_bytes_and_adds_roster_picks_and_phase(self):
        self.start()
        self.mcp("propose_specialist", name="tests", paths=["tests/**"], skills=[], reviewer_only=False,
                 reason="The repo runs Python tests.", brief="Review the tests for regressions.")
        self.mcp("set_phase_specialists", phase_id="PH-2", picks=[{"name": "tests", "reason": "Adds fixtures."}])
        self.mcp("revise_phase", phase_id="PH-2", changes={"name": "Fixture coverage"})
        decision = self.mcp("record_decision", text="Check the new fixtures.")["id"]
        self.mcp("propose_phase", name="Verify fixtures", objective="Verify that fixtures cover failures.",
                 implements=[decision], acceptance={"required_files": {"add": ["tests/test_fixtures.py"]}})
        request_review(self.session, OWNER, runner=reviewer())
        files = render(self.session.state())
        write_proposal(self.session.proposal_dir, files)
        code, output = self.cli("finalize", "--confirm", digest(files)[:8])
        self.assertEqual(code, 0, output)
        self.assertIn("--- pinned/build.yaml", output)
        self.assertIn("+++ prompts/specialists/tests.md", output)
        written = (self.repo / "build.yaml").read_text()
        self.assertIn(self.completed, written)
        self.assertEqual((self.repo / "prompts/finished.md").read_text(), "The original completed prompt.\n")
        cfg = load_config(self.repo / "build.yaml")
        self.assertEqual([phase["number"] for phase in cfg["phases"]], [2, 7, 8])
        self.assertEqual(cfg["phases"][1]["specialists"], [{"name": "tests", "reason": "Adds fixtures."}])
        self.assertEqual(cfg["phases"][1]["name"], "Fixture coverage")
        self.assertTrue((self.repo / cfg["specialists"]["tests"]["brief"]).is_file())
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), self.commit)
        self.assertEqual(self.trust.load()["governance_sha"], self.commit)
