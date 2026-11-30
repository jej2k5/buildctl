"""Claude and Codex get their prompt on standard input, so a large review never meets the
operating system's command-line limit (1 MB on macOS; wyrit's phase 33 review hit it)."""
import json
import tempfile
import unittest
from pathlib import Path

from buildctl.supervisor import evidence as ev
from buildctl.supervisor.agents import RoleRunner, prompt_on_stdin
from buildctl.supervisor.isolation import FakeIsolationBackend, IsolationContext

from .test_evidence import role_config, script

# Writes what it was given to the result file, the way an agent writes its answer.
ECHO = """
import json, sys
args = sys.argv[1:]
out = args[args.index("--out") + 1]
data = sys.stdin.read()
json.dump({"argv": args, "stdin_bytes": len(data), "head": data[:40], "tail": data[-40:]}, open(out, "w"))
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "done"}))
"""
BIG = "A" * 3_000_000 + "the end"  # three times macOS's limit for all arguments together


class PromptPlacementTests(unittest.TestCase):
    def test_claude_reads_the_prompt_from_stdin(self):
        command, moved = prompt_on_stdin(["claude", "-p", "{prompt}", "--output-format", "stream-json"])
        self.assertTrue(moved)
        self.assertEqual(command, ["claude", "-p", "--output-format", "stream-json"])

    def test_codex_reads_it_through_a_dash(self):
        command, moved = prompt_on_stdin(["/opt/bin/codex", "exec", "--json", "--output-last-message", "{output}", "{prompt}"])
        self.assertTrue(moved)
        self.assertEqual(command[-1], "-")
        self.assertIn("{output}", command)

    def test_other_programs_keep_the_prompt_as_an_argument(self):
        debate = ["agent-debate", "--prompt", "{prompt}", "--output", "{output}"]
        self.assertEqual(prompt_on_stdin(debate), (debate, False))
        no_prompt = ["claude", "-p", "--version"]
        self.assertEqual(prompt_on_stdin(no_prompt), (no_prompt, False))

    def test_a_prompt_inside_a_larger_argument_stays_put(self):
        command = ["claude", "-p", "--append-system-prompt={prompt}"]
        self.assertEqual(prompt_on_stdin(command), (command, False))


class LargePromptTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.workspace = self.root / "workspace"; self.workspace.mkdir()
        self.control = self.root / "control"; self.control.mkdir()

    def run_claude(self, recorded):
        claude = script(self.root / "bin", "claude", ECHO)
        command = [str(claude), "-p", "{prompt}", "--out", "{output}"]
        store = None
        if recorded:
            store = ev.EvidenceStore(self.control)
            store.operation = ("phase-1:review-1:1", 1, 1)
        context = IsolationContext("implementer", self.workspace, self.control, self.root / "repo")
        runner = RoleRunner({"roles": {"implementer": role_config(command)}}, FakeIsolationBackend(), context,
                            evidence=store)
        output = self.control / "artifacts" / "RESULT.json"
        output.parent.mkdir(exist_ok=True)
        return runner.run("implementer", BIG, output, 30.0, credentials={})

    def check(self, result):
        self.assertEqual(result["stdin_bytes"], len(BIG))
        self.assertTrue(result["tail"].endswith("the end"))
        self.assertNotIn("{prompt}", result["argv"])
        self.assertTrue(all(len(arg) < 4096 for arg in result["argv"]), "the prompt is not on the command line")

    def test_a_prompt_over_the_limit_reaches_an_unrecorded_call(self):
        self.check(self.run_claude(recorded=False))

    def test_a_prompt_over_the_limit_reaches_a_recorded_call(self):
        self.check(self.run_claude(recorded=True))

    def test_the_prompt_file_is_private(self):
        self.run_claude(recorded=False)
        files = list(self.workspace.rglob("prompt.txt"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
