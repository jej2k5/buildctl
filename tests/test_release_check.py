"""Exercise the host release check without installing tools or nesting sandboxes."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from buildctl.supervisor.claude import ClaudeAdapter
from buildctl.supervisor.codex import CodexAdapter
from buildctl.supervisor.evidence import adapter_for
from buildctl.supervisor.gates import node_lock_packages
from buildctl.supervisor.phases import load_config, phases_from
from buildctl.supervisor.review import validate_review
from scripts import release_check as check


class ReleaseCheckTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        # Resolved: on macOS the temp folder is /var/..., which is a link to /private/var/....
        self.root = Path(directory.name).resolve()

    def test_arguments(self):
        args = check.arguments(["--from", "HEAD", "--project", ".", "--with-typescript", "--keep"])
        self.assertEqual((args.source, args.project), ("HEAD", Path(".")))
        self.assertTrue(args.with_typescript and args.keep)
        self.assertFalse(check.arguments(["--from", "/candidate"]).with_typescript)

    def test_hidden_python_and_node_symlinks_are_refused(self):
        home = self.root / "home"
        home.mkdir()
        hidden = home / "python3"
        hidden.touch()
        launcher = self.root / "buildctl"
        launcher.write_text(f"#!{hidden}\n")
        with mock.patch.object(check.shutil, "which", return_value=str(launcher)):
            with self.assertRaisesRegex(check.CheckError, "Python is inside the home folder"):
                check.installed_python({}, home)
        node = self.root / "node"
        node.symlink_to(hidden)
        with mock.patch.object(check.shutil, "which", return_value=str(node)):
            with self.assertRaisesRegex(check.CheckError, "node is inside the home folder"):
                check.node_tools({}, home, False)

    def test_fixtures_load_and_lockfiles_pin_the_expected_packages(self):
        for kind in ("python", "node", "typescript"):
            with self.subTest(kind=kind):
                project = self.root / kind
                check.create_fixture(kind, project, self.root / "agents")
                config = load_config(project / "build.yaml")
                commands = config["phase_defaults"]["commands"]
                if kind == "python":
                    self.assertEqual(commands, [["{python}", "-m", "unittest"]])
                else:
                    lock = (project / "package-lock.json").read_bytes()
                    self.assertEqual(node_lock_packages(lock), int(kind == "typescript"))
                    manifest = json.loads((project / "package.json").read_text())
                    self.assertEqual(manifest.get("devDependencies"),
                                     json.loads(lock)["packages"][""].get("devDependencies"))
                    self.assertEqual(commands[-1], ["{node}", "--test"])
                    if kind == "typescript":
                        self.assertEqual(commands[0], ["{npx}", "tsc", "--noEmit"])

    def test_stand_ins_use_the_real_result_and_usage_contracts(self):
        project = self.root / "fixture"
        agents = self.root / "agents"
        check.make_agents(agents, Path(sys.executable).resolve())
        check.create_fixture("python", project, agents)
        config = load_config(project / "build.yaml")
        phase = phases_from(config, project)[0]
        result_path = self.root / "result.json"
        def run_agent(cli, args, prompt):
            run = subprocess.run([str(agents / cli), *args], input=prompt, cwd=project,
                                 capture_output=True, text=True, check=True)
            adapter = adapter_for([cli])
            for line in run.stdout.splitlines():
                adapter.feed(line)
            self.assertTrue(adapter.final_seen)
            self.assertGreater(adapter.usage["output_tokens"], 0)
            return adapter

        def implement(role, prompt, output, timeout, **kwargs):
            adapter = run_agent("codex", ["--output-last-message", str(output)], prompt)
            self.assertEqual(adapter.usage["cached_input_tokens"], 20)
            return json.loads(output.read_text())

        runner = SimpleNamespace(config=config, run=implement)
        result = CodexAdapter(runner, project).implement(phase, result_path, 1)
        self.assertEqual(result["files_changed"], ["answer.py"])
        self.assertIn("return 42", (project / "answer.py").read_text())

        coverage = {"path": "answer.py", "digest": "d" * 64, "change_type": "modified"}
        evidence = {
            "delta_id": "x", "digest": "y", "governance_sha": "g", "snapshot_digest": "s",
            "base_sha": "b", "phase": 0, "reviewer": {"vendor": "anthropic"},
            "coverage": [coverage], "diff": "", "changed_files": [], "gates": [], "tests": "",
        }
        prompt = ClaudeAdapter(runner, project).build_prompt(phase, evidence, result)
        adapter = run_agent("claude", [], prompt)
        self.assertGreater(adapter.usage["reported_cost_usd"], 0)
        expected = dict(evidence, evidence_digest=evidence["digest"],
                        coverage={(coverage["path"], coverage["digest"], coverage["change_type"])})
        validate_review(json.loads(adapter.result_text), expected)

    def test_output_checks(self):
        for bad in ("Total $2", "Reported $0.123456", "$3.10e2", "$3.1",
                    "Traceback (most recent call last):", "wait \u2014 stop",
                    "buildctl: GATE_ENVIRONMENT_FAILURE", '{"stop_code": "PHASE_FAILED"}',
                    json.dumps({"detail": "wait \u2014 stop"})):
            with self.subTest(bad=bad):
                self.assertTrue(check.output_problems(bad))
        for clean in ("Total $1,234.00 and $0.12", "PHASE_FAILED: The phase failed.",
                      '{"escalation_code":"PHASE_FAILED","escalation_detail":"The phase failed."}',
                      '{"escalation": {"code": "PHASE_FAILED", "meaning": "The phase failed."}}'):
            with self.subTest(clean=clean):
                self.assertEqual(check.output_problems(clean), [])

    def test_fake_commands_write_all_steps_and_publish_same_result(self):
        project = self.root / "project"
        project.mkdir()
        (project / "build.yaml").touch()
        scratch, output = self.root / "scratch", self.root / "output"
        for folder in (scratch, output):
            folder.mkdir()
        candidate = "a" * 40
        initial = "b" * 40
        phase = "c" * 40
        runs = {}

        def fake_run(argv, *, cwd, env, stdout, stderr, **kwargs):
            exit_code = 0
            if argv[0] == "git":
                if "--show-toplevel" in argv:
                    print(project, file=stdout)
                elif "rev-parse" in argv:
                    completed = runs.get(cwd, 0) > 0
                    print(candidate if "--verify" in argv else
                          phase if completed and argv[-1] == "HEAD" else initial, file=stdout)
            elif argv[0] == "uv":
                launcher = scratch / "bin/buildctl"
                launcher.parent.mkdir()
                launcher.touch()
            else:
                self.assertEqual(env["BUILDCTL_STATE_DIR"], str(scratch / f"{cwd.name}-state"))
                if argv[1] == "run":
                    runs[cwd] = runs.get(cwd, 0) + 1
                    exit_code = 2 if runs[cwd] == 1 else 0
                elif argv[1] == "status":
                    status = {"completed_phases": [0], "status": "complete"}
                    if runs[cwd] == 1:
                        status.update(escalation_code="CHECKPOINT_REQUIRED", pending_approval={
                            "checkpoint": "mvp_completion", "phase": 0, "nonce": "fixture",
                        })
                    print(json.dumps(status), file=stdout)
                elif argv[1] == "costs":
                    print("Reported $0.12\ncodex tokens\nclaude tokens", file=stdout)
                elif argv[1:3] == ["evidence", "verify"]:
                    self.assertEqual(argv[-1], phase)
                    print(json.dumps({"status": "verified", "commit": phase, "phase": 0}), file=stdout)
            return SimpleNamespace(returncode=exit_code)

        env = {"PATH": "/usr/bin", "BUILDCTL_STATE_DIR": str(self.root / "control")}
        with (mock.patch.dict(check.os.environ, env, clear=True),
              mock.patch.object(check.tempfile, "mkdtemp", side_effect=[str(scratch), str(output)]),
              mock.patch.object(check, "installed_python", return_value=Path(sys.executable)),
              mock.patch.object(check, "node_tools"),
              mock.patch.object(check.subprocess, "run", side_effect=fake_run),
              redirect_stdout(io.StringIO())):
            self.assertEqual(check.main(["--from", "HEAD", "--project", str(project)]), 0)
        result = json.loads((output / "release-check.json").read_text())
        self.assertEqual(result, json.loads((self.root / "control/release-check.json").read_text()))
        expected = {"candidate", "Python", "Node", "install", "stand-ins", "project result", "cleanup"}
        expected.update(f"{kind}/{step}" for kind in ("python", "node") for step in check.PROJECT_STEPS)
        self.assertEqual({row["name"] for row in result["steps"]}, expected)
        self.assertTrue(all(row["status"] == "passed" for row in result["steps"]))
        self.assertEqual(result["commit"], candidate)
        self.assertEqual(result["output_dir"], str(output))
        self.assertFalse(scratch.exists())
