"""CLI actions keep the package selection of the UI's interpreter."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import buildctl
from buildctl_ui import cli
from buildctl_ui.actions import Build
from buildctl_ui.draft import Draft
from buildctl_ui.server import handler_for

from .test_console import PORT, TOKEN, connect


class IsolatedActions(unittest.TestCase):
    def test_actions_ignore_packages_in_the_launch_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            for program in ("buildctl", "buildctl_drafts", "buildctl_discover"):
                package = repo / program
                package.mkdir()
                (package / "__init__.py").write_text("raise RuntimeError('checkout package was loaded')\n")

            build = Build.open(repo, repo / "state")
            original = Path.cwd()
            try:
                os.chdir(repo)
                with patch.object(sys, "path", [str(repo), *sys.path]), patch.dict(
                    os.environ, {"PYTHONPATH": str(repo), "BUILDCTL_TEST_UNRELATED": "discard me"}
                ):
                    for program in ("buildctl", "buildctl_drafts"):
                        with self.subTest(program=program):
                            job = build._run(["--help"], detached=False, program=program)
                            self.assertEqual(job.returncode, 0, job.output)
                            self.assertIn("usage:", job.output)
                    self.assertIn("usage:", Draft(repo, "example")._discover("--help"))
                    self.assertNotIn("PYTHONPATH", cli.environment())
                    self.assertNotIn("BUILDCTL_TEST_UNRELATED", cli.environment())
            finally:
                os.chdir(original)

    def test_subprocess_options_for_all_launch_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            build = Build.open(repo, repo / "state")
            with patch("buildctl_ui.actions.subprocess.run", return_value=Mock(stdout="", stderr="")) as run:
                build._run(["status"], detached=False)
            with patch("buildctl_ui.actions.subprocess.Popen") as launch:
                build._run_drafts(["make"], detached=True)
            with patch("buildctl_ui.draft.subprocess.run") as discover:
                Draft(repo, "example")._discover("status")
            for process, program in ((run, "buildctl"), (launch, "buildctl_drafts"), (discover, "buildctl_discover")):
                with self.subTest(program=program):
                    command = process.call_args.args[0]
                    self.assertIn("-I", command)
                    self.assertIn(program, command)
                    self.assertFalse(process.call_args.kwargs["cwd"].is_relative_to(repo))
            for process in (run, launch):
                self.assertEqual(process.call_args.kwargs["env"]["BUILDCTL_STATE_DIR"], str(build.control_root))

    def test_web_model_reports_the_warning_only_for_checkout_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            build = Mock(repo=repo, model=Mock(return_value={}))
            for location, expected in ((repo / "buildctl", cli.CHECKOUT_WARNING), (repo.parent, None)):
                with self.subTest(location=location), patch.object(buildctl, "__file__", str(location / "__init__.py")):
                    handler = handler_for(build, TOKEN, [PORT])
                    connection = connect(handler)
                    try:
                        connection.request("GET", "/api/model",
                                           headers={"Host": f"127.0.0.1:{PORT}", "X-Buildctl-Token": TOKEN})
                        response = connection.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertEqual(json.loads(response.read())["checkout_warning"], expected)
                    finally:
                        connection.close()


class TerminalStartupWarning(unittest.IsolatedAsyncioTestCase):
    async def test_banner_shows_only_for_checkout_imports(self):
        try:
            from buildctl_ui import tui
        except ImportError:
            self.skipTest("Textual isn't installed")

        class QuietApp(tui.BuildctlTUI):
            def action_refresh(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            for location, expected in ((repo / "buildctl", True), (repo.parent, False)):
                with self.subTest(location=location), patch.object(buildctl, "__file__", str(location / "__init__.py")):
                    app = QuietApp(Mock(repo=repo))
                    async with app.run_test():
                        banners = list(app.query("#checkout-warning"))
                        self.assertEqual(bool(banners), expected)
                        if banners:
                            self.assertIn(cli.CHECKOUT_WARNING, str(banners[0].render()))
