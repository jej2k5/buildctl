from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from buildctl_discover import __main__ as cli
from buildctl_discover.server import Unavailable


def exchange(lines):
    """Run `serve` from the current directory over the given JSON-RPC messages; return the replies."""
    reader = io.StringIO("".join(json.dumps(line) + "\n" for line in lines))
    writer, log = io.StringIO(), io.StringIO()
    original = Unavailable.serve

    def serve(self, *_args, **_kwargs):
        original(self, reader, writer, log)

    with mock.patch.object(Unavailable, "serve", serve), mock.patch("sys.stderr", log):
        code = cli.main(["serve"])
    return code, [json.loads(line) for line in writer.getvalue().splitlines()], log.getvalue()


MESSAGES = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_session", "arguments": {}}},
    {"jsonrpc": "2.0", "id": 4, "method": "prompts/list"},
]


class ServeWithoutSession(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.folder = Path(self.temporary.name).resolve() / "project"
        self.folder.mkdir()
        self.state = Path(self.temporary.name).resolve() / "state"
        patcher = mock.patch.dict(os.environ, {"BUILDCTL_DISCOVER_STATE_DIR": str(self.state)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_outside_a_git_repository_it_stays_up_and_says_how_to_fix_it(self):
        os.chdir(self.folder)
        code, replies, log = exchange(MESSAGES)
        self.assertEqual(code, 0)
        self.assertEqual([reply["id"] for reply in replies], [1, 2, 3, 4])
        self.assertIn("Not attached", replies[0]["result"]["instructions"])
        self.assertEqual([tool["name"] for tool in replies[1]["result"]["tools"]], ["get_session"])
        call = replies[2]["result"]
        self.assertTrue(call["isError"])
        self.assertIn("not inside a Git repository", call["content"][0]["text"])
        self.assertIn("reconnect this tool", call["content"][0]["text"])
        self.assertEqual(replies[3]["result"]["prompts"], [])
        self.assertIn("serving without a session", log)

    def test_in_a_repository_without_a_session_it_names_the_start_command(self):
        subprocess.run(["git", "init", "-q", str(self.folder)], check=True)
        os.chdir(self.folder)
        code, replies, _log = exchange(MESSAGES)
        self.assertEqual(code, 0)
        text = replies[2]["result"]["content"][0]["text"]
        self.assertIn("No discovery session named 'default'", text)
        self.assertIn("buildctl-discover start", text)
        self.assertIn(str(self.folder), text)

    def test_it_records_nothing(self):
        subprocess.run(["git", "init", "-q", str(self.folder)], check=True)
        os.chdir(self.folder)
        exchange(MESSAGES + [{"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                              "params": {"name": "set_thesis", "arguments": {"text": "x"}}}])
        self.assertFalse(self.state.exists())
        self.assertEqual(subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout, "")

    def test_a_damaged_record_still_exits_loudly(self):
        subprocess.run(["git", "init", "-q", str(self.folder)], check=True)
        os.chdir(self.folder)
        with mock.patch.object(cli.Session, "state", side_effect=cli.AuditIntegrityError("chain broken")), \
                mock.patch("sys.stderr", io.StringIO()) as log:
            self.assertEqual(cli.main(["serve"]), 2)
        self.assertIn("chain broken", log.getvalue())

if __name__ == "__main__":
    unittest.main()
