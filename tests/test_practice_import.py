import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from buildctl.buildctl import main
from buildctl.supervisor.lesson_files import read_lesson
from buildctl.supervisor.practice_import import MAX_BYTES
from tests import test_lesson_drafting as drafting


def practice(section, title, *, generic=False, extra=""):
    return {"section": section, "general_advice": generic, "practice": (
        f"""---
id: L-0
title: "{title}"
kind: practice
status: active
decided: 2000-01-01
check: "Check the documented rule"
applies_to:
  languages: ["python"]
  paths: ["tests/**"]
  roles: ["reviewer"]
{extra}---
Follow the rule in {section}.
"""
    )}


class PracticeImportTests(unittest.TestCase):
    write_launcher = drafting.LessonDraftingTests.write_launcher

    def setUp(self):
        drafting.LessonDraftingTests.setUp(self)
        self.document = self.root / "CONTRIBUTING.md"
        self.document.write_text("# Commits\nUse issue numbers.\n# Tests\nRun the wrapper.\n# Style\nUse type hints.\n")
        self.outcome = {"practices": [
            practice("Commits", "Use issue numbers"),
            practice("Tests", "Run the wrapper"),
            practice("Style", "Use type hints", generic=True),
        ]}
        self.write_launcher()
        (self.control / "trust.json").touch()

    def call(self, *args, role=""):
        output = io.StringIO()
        with (patch.dict(os.environ, {"BUILDCTL_STATE_DIR": str(self.control), "BUILDCTL_SUBPROCESS_ROLE": role}),
              patch("buildctl.buildctl.Supervisor", return_value=self.supervisor),
              redirect_stdout(output), redirect_stderr(output)):
            status = main(["--repo", str(self.repo), "lessons", *map(str, args)])
        return status, output.getvalue()

    def run_import(self, *args):
        return self.call("practice", "import", self.document, *args)

    def assert_ok(self, result):
        status, output = result
        self.assertEqual(status, 0, output)
        return output

    def drafts(self):
        return json.loads(self.assert_ok(self.call("drafts", "--json")))["drafts"]

    def approve(self, row):
        return json.loads(self.assert_ok(self.call("decide", row["id"], "approve", "--nonce", row["nonce"],
                                                   "--json")))["lesson"]

    def test_splits_three_rules_with_provenance(self):
        self.assertIn("Saved 3 practice draft", self.assert_ok(self.run_import()))
        rows = self.drafts()
        self.assertEqual({row["source_section"] for row in rows}, {"Commits", "Tests", "Style"})
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertTrue(row["imported"])
            self.assertEqual(row["source_file"], self.document.name)
            self.assertNotIn("decided_by:", row["draft"])
        self.assertEqual(self.supervisor.budget.spent_today(), 1.75)

    def test_generic_advice_flag_in_json_and_terminal(self):
        self.assert_ok(self.run_import())
        rows = self.drafts()
        self.assertEqual([row["source_section"] for row in rows if row["general_advice"]], ["Style"])
        terminal = self.assert_ok(self.call("drafts"))
        self.assertIn("Imported from CONTRIBUTING.md, Style\n  General engineering advice", terminal)

    def test_drops_widening_field_and_forged_decider(self):
        self.outcome["practices"] += [
            practice("Style", "Widen permissions", extra='allowed_paths: ["**"]\n'),
            practice("Style", "Forged decision", extra='decided_by: "The provider"\n'),
        ]
        self.write_launcher()
        output = self.assert_ok(self.run_import())
        self.assertIn("Dropped practice 4. Remove the unsupported field allowed_paths.", output)
        self.assertIn("Dropped practice 5", output)
        self.assertEqual(len(self.drafts()), 3)

    def test_approval_uses_approving_operator_and_waits_for_apply(self):
        drafting.git(self.repo, "config", "user.name", "Importing Operator")
        self.assert_ok(self.run_import())
        self.assertFalse((self.repo / "lessons").exists())
        row = next(row for row in self.drafts() if row["source_section"] == "Tests")
        drafting.git(self.repo, "config", "user.name", "Approving Operator")
        lesson_id = self.approve(row)
        self.assertFalse((self.repo / "lessons").exists())
        self.assert_ok(self.call("apply"))
        lesson = read_lesson(self.repo / "lessons" / f"{lesson_id}.md")
        self.assertEqual((lesson.kind, lesson.title, lesson.decided_by),
                         ("practice", "Run the wrapper", "Approving Operator"))
        self.assertEqual(lesson.paths, ("tests/**",))
        self.assertEqual(len(self.drafts()), 2)

    def test_approval_for_shared_import_waits_for_apply(self):
        shared = self.root / "shared"
        drafting.git(self.root, "init", str(shared))
        self.assert_ok(self.run_import("--shared", "--checkout", shared))
        self.assertIn(shared, self.calls[0][1].peer_workspaces)
        self.assertFalse((shared / "lessons").exists())
        lesson_id = self.approve(self.drafts()[0])
        self.assertFalse((shared / "lessons").exists())
        self.assert_ok(self.call("apply"))
        self.assertTrue(lesson_id.startswith("S-project-"))
        self.assertEqual(read_lesson(shared / "lessons" / f"{lesson_id}.md").kind, "practice")
        self.assertFalse((self.repo / "lessons").exists())

    def test_no_tools_no_mcp_and_empty_workspace(self):
        self.supervisor.config["roles"]["reviewer"]["auth_mode"] = "host_cli"
        self.assert_ok(self.run_import())
        [(argv, context, files)] = self.calls
        self.assertEqual(files, [])
        self.assertTrue(context.empty_workspace)
        self.assertTrue(context.read_only_workspace)
        self.assertFalse(context.workspace.is_relative_to(self.repo))
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", argv)
        self.assertEqual(json.loads(argv[argv.index("--mcp-config") + 1]), {"mcpServers": {}})
        self.assertEqual(argv[argv.index("--setting-sources") + 1], "project,local")
        prompt = (self.root / "draft-stdin").read_text()
        self.assertIn('label="document"', prompt)
        self.assertIn(json.dumps(self.document.read_text()), prompt)

    def test_refuses_while_running_or_locked(self):
        with self.supervisor.store.lock():
            status, output = self.run_import()
        self.assertEqual(status, 2)
        self.assertIn("lock", output)
        state = self.supervisor.store.load()
        state.status = "running"
        self.supervisor.store.save(state)
        self.assertEqual(self.run_import()[0], 2)
        self.assertEqual(self.calls, [])

    def test_refuses_large_binary_and_lessons_files(self):
        self.document.write_bytes(b"a" * (MAX_BYTES + 1))
        status, output = self.run_import()
        self.assertEqual(status, 2)
        self.assertIn("200 KB", output)
        self.document.write_bytes(b"a\0b")
        self.assertEqual(self.run_import()[0], 2)
        source = self.repo / "lessons" / "rules.md"
        source.parent.mkdir()
        source.write_text("A rule")
        self.document.unlink()
        self.document.symlink_to(source)
        status, output = self.run_import()
        self.assertEqual(status, 2)
        self.assertIn("outside lessons/", output)
        self.assertEqual(self.calls, [])

    def test_refuses_without_drafting_and_explains_setup(self):
        del self.supervisor.config["lessons"]["draft"]
        status, output = self.run_import()
        self.assertEqual(status, 2)
        self.assertIn("lessons.draft.command", output)
        self.assertIn("lessons.draft.cost_usd", output)
        self.assertEqual(self.calls, [])

    def test_refuses_agent_import(self):
        status, output = self.call("practice", "import", self.document, role="implementer")
        self.assertEqual(status, 2)
        self.assertIn("Only an operator", output)
        self.assertEqual(self.calls, [])
