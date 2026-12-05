"""A Node project with no packages can run its checks.

The first host run of the 0.4.1 release check found that its Node project could never pass.
With a lockfile that pins no packages, `npm ci` succeeds and writes no node_modules, and
buildctl reported "npm ci finished without producing node_modules", so `{node} --test` never
ran. An empty install is not a failed one. A lockfile that pins packages still has to produce
node_modules.
"""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from buildctl.supervisor import gates
from buildctl.supervisor.gates import MechanicalGates
from buildctl.supervisor.isolation import FakeIsolationBackend

REG = "https://registry.npmjs.org/"
TOOLS = {"{node}": "/opt/n/node", "{npm}": "/opt/n/npm", "{npx}": "/opt/n/npx"}
PG = {"node_modules/pg": {"version": "8.0.0", "resolved": REG + "pg/-/pg-8.0.0.tgz", "integrity": "sha512-abc"}}


def lock(**packages):
    body = {"": {"name": "p"}}
    body.update(packages)
    return json.dumps({"name": "p", "lockfileVersion": 3, "packages": body}).encode()


class EmptyLockfileTests(unittest.TestCase):
    def gate(self, packages):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        workspace, control, repo = root / "ws", root / "ctl", root / "repo"
        for path in (workspace, control, repo):
            path.mkdir()
        (workspace / "package.json").write_text('{"name":"p"}')
        (workspace / "package-lock.json").write_bytes(lock(**packages))
        self.commands = []

        def runner(command, cwd=None, **kwargs):
            # npm ci writes nothing, as real npm does when there is nothing to install.
            self.commands.append(list(command))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(gates, "node_executables", return_value=TOOLS):
            return MechanicalGates(workspace, control, repo, FakeIsolationBackend(), runner=runner).run(
                SimpleNamespace(required_files=[], commands=[["{node}", "--test"]]), 30)

    def test_no_packages_is_an_empty_install_and_the_check_runs(self):
        result = self.gate({})
        provision = [item for item in result.details if item["gate"] == "dependency_provision"][0]
        self.assertTrue(provision["passed"], provision)
        self.assertTrue(result.passed, result.details)
        self.assertIn(["/opt/n/node", "--test"], self.commands)

    def test_pinned_packages_without_node_modules_still_fail(self):
        result = self.gate(PG)
        self.assertFalse(result.passed)
        provision = [item for item in result.details if item["gate"] == "dependency_provision"][0]
        self.assertIn("without producing node_modules", provision["output"])
        self.assertNotIn(["/opt/n/node", "--test"], self.commands)


if __name__ == "__main__":
    unittest.main()
