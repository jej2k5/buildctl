"""Either CLI can fill either role: what each program must prove, and how each is launched."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from buildctl.supervisor.agents import AgentError, RoleRunner
from buildctl.supervisor.isolation import FakeIsolationBackend, IsolationContext
from buildctl.supervisor.phases import ConfigurationError, same_cli_note, validate_role_harnesses
from buildctl.buildctl import Supervisor
from buildctl.supervisor.auth import HostAuthUnsupported

CODEX_BUILDER = ["codex", "exec", "--ignore-user-config", "--dangerously-bypass-approvals-and-sandbox",
                 "--json", "--output-last-message", "{output}", "{prompt}"]
CLAUDE_REVIEWER = ["claude", "-p", "{prompt}", "--no-session-persistence", "--tools", "Read,Grep,Glob",
                   "--output-format", "stream-json", "--verbose"]
CLAUDE_BUILDER = ["claude", "-p", "{prompt}", "--permission-mode", "bypassPermissions",
                  "--output-format", "stream-json", "--verbose"]
CODEX_REVIEWER = ["codex", "exec", "--ignore-user-config", "--dangerously-bypass-approvals-and-sandbox",
                  "--json", "--output-last-message", "{output}", "{prompt}"]


def roles(implementer, reviewer, implementer_auth="host_cli", reviewer_auth="host_cli"):
    return {"implementer": {"command": implementer, "auth_mode": implementer_auth},
            "reviewer": {"command": reviewer, "auth_mode": reviewer_auth}}


def auth_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"auth_mode": "chatgpt", "OPENAI_API_KEY": None,
                                "tokens": {"access_token": "fixture-token", "refresh_token": "refresh",
                                           "id_token": "identity", "account_id": "account"}}))
    os.chmod(path, 0o600)


def fake_cli(directory: Path, name: str) -> str:
    path = directory / name
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)
    return str(path)


class ValidationTests(unittest.TestCase):
    def test_the_usual_pairing_still_validates(self):
        validate_role_harnesses(roles(CODEX_BUILDER, CLAUDE_REVIEWER))

    def test_swapped_pairing_validates_with_a_token_for_claude(self):
        validate_role_harnesses(roles(CLAUDE_BUILDER, CODEX_REVIEWER, implementer_auth="environment"))

    def test_claude_builder_refuses_host_cli_and_names_the_token_route(self):
        with self.assertRaisesRegex(ConfigurationError, "claude setup-token"):
            validate_role_harnesses(roles(CLAUDE_BUILDER, CODEX_REVIEWER))

    def test_claude_builder_must_run_unattended(self):
        prompted = [part for part in CLAUDE_BUILDER if part not in ("--permission-mode", "bypassPermissions")]
        with self.assertRaisesRegex(ConfigurationError, "bypassPermissions"):
            validate_role_harnesses(roles(prompted, CODEX_REVIEWER, implementer_auth="environment"))
        validate_role_harnesses(roles([*prompted, "--dangerously-skip-permissions"], CODEX_REVIEWER,
                                      implementer_auth="environment"))

    def test_claude_documenter_follows_the_builder_rules(self):
        config = roles(CODEX_BUILDER, CLAUDE_REVIEWER)
        config["documenter"] = {"command": CLAUDE_BUILDER, "auth_mode": "host_cli"}
        with self.assertRaisesRegex(ConfigurationError, "documenter"):
            validate_role_harnesses(config)

    def test_codex_reviewer_must_ignore_ambient_config_when_logged_in(self):
        bare = [part for part in CODEX_REVIEWER if part != "--ignore-user-config"]
        with self.assertRaisesRegex(ConfigurationError, "Codex reviewer must ignore ambient user config"):
            validate_role_harnesses(roles(CLAUDE_BUILDER, bare, implementer_auth="environment"))

    def test_codex_reviewer_refuses_a_writing_sandbox(self):
        for flag in (["--sandbox", "workspace-write"], ["-s", "danger-full-access"], ["--sandbox=workspace-write"]):
            with self.subTest(flag=flag), self.assertRaisesRegex(ConfigurationError, "mutation capability"):
                validate_role_harnesses(roles(CLAUDE_BUILDER, [*CODEX_REVIEWER, *flag], implementer_auth="environment"))

    def test_claude_reviewer_rules_are_unchanged(self):
        with self.assertRaisesRegex(ConfigurationError, "non-persistent and tool-restricted"):
            validate_role_harnesses(roles(CODEX_BUILDER, ["claude", "-p", "{prompt}"]))
        with self.assertRaisesRegex(ConfigurationError, "mutation capability"):
            validate_role_harnesses(roles(CODEX_BUILDER, [*CLAUDE_REVIEWER[:5], "Read,Bash", *CLAUDE_REVIEWER[6:]]))

    def test_codex_builder_rule_is_unchanged(self):
        bare = [part for part in CODEX_BUILDER if part != "--ignore-user-config"]
        with self.assertRaisesRegex(ConfigurationError, "host_cli Codex implementer must ignore ambient user config"):
            validate_role_harnesses(roles(bare, CLAUDE_REVIEWER))

    def test_same_program_in_both_roles_gets_a_note(self):
        self.assertIsNone(same_cli_note(roles(CODEX_BUILDER, CLAUDE_REVIEWER)))
        self.assertIsNone(same_cli_note(roles(CLAUDE_BUILDER, CODEX_REVIEWER)))
        self.assertIn("both run codex", same_cli_note(roles(CODEX_BUILDER, CODEX_REVIEWER)))


class LaunchTests(unittest.TestCase):
    def test_codex_reviewer_gets_its_staged_login_and_a_read_only_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); host = root / "host"; workspace = root / "workspace"; workspace.mkdir()
            (workspace / "app.py").write_text("print('hi')\n")
            auth_file(host / ".codex/auth.json")
            codex = fake_cli(root, "codex")
            context = IsolationContext("reviewer", workspace, root / "control", root / "repo", host_home=host)
            config = {"roles": {"reviewer": {"command": [codex, *CODEX_REVIEWER[1:]], "auth_mode": "host_cli",
                                             "credential_env": [], "network": True}}}
            seen = {}

            class Recording(FakeIsolationBackend):
                def command(self, argv, context):
                    seen["context"] = context
                    return argv

            def runner(command, **kwargs):
                seen["env"] = kwargs["env"]
                seen["staged"] = (Path(kwargs["env"]["CODEX_HOME"]) / "auth.json").is_file()
                output = command[command.index("--output-last-message") + 1]
                Path(output).write_text('{"status":"complete"}')
                return subprocess.CompletedProcess(command, 0, "", "")

            result = RoleRunner(config, Recording(), context, runner).run("reviewer", "review", root / "out.json", 1)
            self.assertEqual(result["status"], "complete")
            self.assertTrue(seen["staged"], "Codex's login was staged for the reviewer")
            self.assertTrue(seen["context"].read_only_workspace)
            self.assertFalse(seen["context"].host_session, "a Codex reviewer never needs the operator's HOME")
            self.assertNotEqual(seen["env"].get("HOME"), str(host))
            self.assertFalse(Path(seen["env"]["CODEX_HOME"], "auth.json").exists(), "the staged login is cleaned up")

    def test_codex_reviewer_that_changes_the_workspace_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); host = root / "host"; workspace = root / "workspace"; workspace.mkdir()
            auth_file(host / ".codex/auth.json")
            codex = fake_cli(root, "codex")
            context = IsolationContext("reviewer", workspace, root / "control", root / "repo", host_home=host)
            config = {"roles": {"reviewer": {"command": [codex, *CODEX_REVIEWER[1:]], "auth_mode": "host_cli",
                                             "credential_env": [], "network": True}}}

            def runner(command, **kwargs):
                (workspace / "sneaky.py").write_text("x = 1\n")
                output = command[command.index("--output-last-message") + 1]
                Path(output).write_text('{"status":"complete"}')
                return subprocess.CompletedProcess(command, 0, "", "")

            with self.assertRaisesRegex(AgentError, "REVIEWER_MUTATED_WORKSPACE"):
                RoleRunner(config, FakeIsolationBackend(), context, runner).run("reviewer", "review", root / "o.json", 1)

    def test_claude_builder_with_a_token_runs_in_the_isolated_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); host = root / "host"; host.mkdir(); workspace = root / "workspace"; workspace.mkdir()
            claude = fake_cli(root, "claude")
            context = IsolationContext("implementer", workspace, root / "control", root / "repo", host_home=host)
            config = {"roles": {"implementer": {"command": [claude, *CLAUDE_BUILDER[1:]], "auth_mode": "environment",
                                                "credential_env": ["CLAUDE_CODE_OAUTH_TOKEN"], "network": True}}}
            seen = {}

            class Recording(FakeIsolationBackend):
                def command(self, argv, context):
                    seen["context"] = context
                    return argv

            def runner(command, **kwargs):
                seen["env"] = kwargs["env"]; seen["argv"] = command
                return subprocess.CompletedProcess(command, 0, '{"status":"complete"}', "")

            token = "test-oauth-" + "x" * 20
            result = RoleRunner(config, Recording(), context, runner).run(
                "implementer", "build", root / "out.json", 1, credentials={"CLAUDE_CODE_OAUTH_TOKEN": token})
            self.assertEqual(result["status"], "complete")
            self.assertFalse(seen["context"].read_only_workspace)
            self.assertFalse(seen["context"].host_session)
            self.assertEqual(seen["env"]["CLAUDE_CODE_OAUTH_TOKEN"], token)
            self.assertNotEqual(seen["env"]["HOME"], str(host))
            self.assertNotIn("CODEX_HOME", seen["env"])
            self.assertIn("--setting-sources", seen["argv"])

    def test_claude_builder_logged_in_through_the_cli_is_refused_at_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); workspace = root / "workspace"; workspace.mkdir()
            claude = fake_cli(root, "claude")
            context = IsolationContext("implementer", workspace, root / "control", root / "repo", host_home=root)
            config = {"roles": {"implementer": {"command": [claude, *CLAUDE_BUILDER[1:]], "auth_mode": "host_cli",
                                                "credential_env": [], "network": True}}}
            runner = lambda command, **kwargs: self.fail("must not launch")
            with self.assertRaisesRegex(AgentError, "IMPLEMENTER_HOST_CLI_UNSUPPORTED"):
                RoleRunner(config, FakeIsolationBackend(), context, runner).run("implementer", "build", root / "o.json", 1)


class AuthenticationTests(unittest.TestCase):
    def preflight_runner(self, argv, **kwargs):
        if argv[0] == "codex":
            return subprocess.CompletedProcess(argv, 0, "Logged in using ChatGPT", "")
        return subprocess.CompletedProcess(argv, 0, json.dumps({"loggedIn": True, "authMethod": "claude.ai"}), "")

    def supervisor(self, config):
        supervisor = Supervisor.__new__(Supervisor)
        supervisor.config = config; supervisor.runner = self.preflight_runner
        return supervisor

    def test_codex_reviewer_requires_the_codex_login(self):
        config = {"roles": {"reviewer": {"command": CODEX_REVIEWER, "auth_mode": "host_cli", "credential_env": []}}}
        with tempfile.TemporaryDirectory() as directory:
            auth_file(Path(directory) / ".codex/auth.json")
            previous = os.environ.get("HOME"); os.environ["HOME"] = directory
            try:
                self.assertIsNone(self.supervisor(config)._require_authentication("reviewer"))
            finally:
                os.environ["HOME"] = previous

    def test_claude_builder_on_host_cli_is_unsupported(self):
        config = {"roles": {"implementer": {"command": CLAUDE_BUILDER, "auth_mode": "host_cli", "credential_env": []}}}
        with self.assertRaisesRegex(HostAuthUnsupported, "claude setup-token"):
            self.supervisor(config)._require_authentication("implementer")


if __name__ == "__main__":
    unittest.main()
