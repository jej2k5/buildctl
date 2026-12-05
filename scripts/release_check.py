"""Run the installed release candidate on disposable projects from the host."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "scripts/release_check"
PROJECT_STEPS = (
    "fixture", "git init", "initial commit", "trust init", "isolation verify", "run",
    "checkpoint", "status", "costs", "inspect", "phase commit", "evidence verify",
)
DOLLARS = re.compile(r"\$[+-]?[0-9][0-9,]*(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
CENTS = re.compile(r"\$[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)\.[0-9]{2}")
STOP_CODE = re.compile(r"[A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+")
WORDS = re.compile(r"\b[A-Za-z][a-z]+\b")


class CheckError(RuntimeError):
    pass


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="source", required=True, help="Git checkout path or commit ref")
    parser.add_argument("--project", type=Path, help="buildctl project to receive release-check.json")
    parser.add_argument("--with-typescript", action="store_true", help="also download and check TypeScript")
    parser.add_argument("--keep", action="store_true", help="keep the scratch projects and tool installation")
    return parser.parse_args(argv)


def visible_tool(name, path, home):
    path = path.absolute()
    resolved = path.resolve()
    homes = {home, home.resolve()}
    if any(path.is_relative_to(each) or resolved.is_relative_to(each) for each in homes):
        raise CheckError(f"{name} is inside the home folder ({path}, resolves to {resolved}). "
                         f"The gate sandbox hides it. Install {name} outside the home folder.")
    return resolved


def installed_python(env, home):
    launcher = shutil.which("buildctl", path=env.get("PATH"))
    if not launcher:
        raise CheckError("buildctl was not found on PATH. Install buildctl first.")
    with Path(launcher).open("rb") as stream:
        first = stream.readline(4096).decode("utf-8", errors="replace").strip()
        second = stream.readline(4096).decode("utf-8", errors="replace").strip()
    # uv can emit a shell trampoline when the interpreter path needs quoting.
    if first == "#!/bin/sh" and second.startswith("'''exec' "):
        command = shlex.split(second[len("'''exec' "):])
    else:
        command = [first[2:]] if first.startswith("#!") else []
    if not command or not Path(command[0]).is_absolute() or not Path(command[0]).name.startswith("python"):
        raise CheckError(f"Could not find the Python in the buildctl launcher at {launcher}. "
                         "Put the uv-installed buildctl on PATH.")
    python = visible_tool("Python", Path(command[0]).resolve(), home)
    if not python.is_file():
        raise CheckError(f"The installed buildctl Python is missing at {python}.")
    return python


def node_tools(env, home, with_typescript):
    for name in (("node", "npm", "npx") if with_typescript else ("node", "npm")):
        found = shutil.which(name, path=env.get("PATH"))
        if not found:
            raise CheckError(f"{name} was not found on PATH. Install Node outside the home folder.")
        visible_tool(name, Path(found), home)


def plain_words(value):
    return isinstance(value, str) and len(WORDS.findall(STOP_CODE.sub("", value))) >= 2


def raw_stop(value):
    if isinstance(value, list):
        return any(raw_stop(item) for item in value)
    if not isinstance(value, dict):
        return False
    for key, item in value.items():
        if (key in {"code", "error_code", "stop_code", "escalation_code", "status"} and isinstance(item, str)
                and STOP_CODE.fullmatch(item)):
            nearby = (value.get(name) for name in ("detail", "escalation_detail", "meaning", "message", "reason"))
            if not any(map(plain_words, nearby)):
                return True
        if raw_stop(item):
            return True
    return False


def output_problems(output):
    try:
        structured = json.loads(output)
    except ValueError:
        structured = None
    if structured is not None:
        output = json.dumps(structured, ensure_ascii=False)
    problems = []
    if any(not CENTS.fullmatch(match[0]) for match in DOLLARS.finditer(output)):
        problems.append("A dollar amount does not have exactly two decimal places.")
    if "Traceback (most recent call last):" in output:
        problems.append("Output contains a Python traceback.")
    if "\u2014" in output:
        problems.append("Output contains an em dash.")
    if structured is not None:
        bare_stop = raw_stop(structured)
    else:
        bare_stop = any(
            re.match(r"^\s*(?:buildctl:\s*)?[A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+\b", line)
            and not plain_words(re.sub(r"^\s*buildctl:\s*", "", line))
            for line in output.splitlines()
        )
    if bare_stop:
        problems.append("A stop code has no plain words beside it.")
    return problems


def json_file(path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".release-check-", delete=False) as stream:
        pending = Path(stream.name)
        try:
            json.dump(value, stream, indent=2)
            stream.write("\n")
            stream.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def project_control(project, environ):
    override = environ.get("BUILDCTL_STATE_DIR")
    if override:
        control = Path(override).resolve()
    else:
        state_home = Path(environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
        identity = hashlib.sha256(str(project).encode()).hexdigest()[:16]
        control = state_home / "buildctl" / identity
    record = control / "repo.json"
    if record.exists() and Path(json.loads(record.read_text())["path"]).resolve() != project:
        raise CheckError(f"The control folder at {control} belongs to another project.")
    return control


def create_fixture(kind, repo, agents):
    shutil.copytree(FIXTURES / ("python" if kind == "python" else "node"), repo)
    if kind == "typescript":
        shutil.copytree(FIXTURES / kind, repo, dirs_exist_ok=True)
    (repo / "prompts").mkdir()
    shutil.copyfile(FIXTURES / "fix.md", repo / "prompts/fix.md")
    config = json.loads((FIXTURES / "build.json").read_text())
    for role, program in (("implementer", "codex"), ("reviewer", "claude")):
        config["roles"][role]["command"][0] = str(agents / program)
    acceptance = config["phase_defaults"]
    module = "answer.py" if kind == "python" else "answer.js"
    acceptance["allowed_paths"] = acceptance["required_files"] = [module]
    acceptance["commands"] = [["{python}", "-m", "unittest"]] if kind == "python" else [["{node}", "--test"]]
    if kind == "typescript":
        acceptance["commands"].insert(0, ["{npx}", "tsc", "--noEmit"])
    (repo / "build.yaml").write_text(json.dumps(config, indent=2) + "\n")
    (repo / ".gitignore").write_text("__pycache__/\n")


def make_agents(directory, python):
    directory.mkdir()
    for source in (FIXTURES / "agents").iterdir():
        target = directory / source.name
        trampoline = "#!/bin/sh\n'''exec' " + shlex.quote(str(python)) + ' "$0" "$@"\n\' \'\'\'\n'
        target.write_text(trampoline + source.read_text())
        target.chmod(0o700)


def host_environment(environ, scratch):
    # Keep caller-specific Git, uv, Python and buildctl settings out of child processes.
    env = {key: environ[key] for key in ("HOME", "PATH", "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR")
           if key in environ}
    env.update(TMPDIR=str(scratch), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_AUTHOR_NAME="Release check", GIT_COMMITTER_NAME="Release check",
               GIT_AUTHOR_EMAIL="release-check@example.invalid", GIT_COMMITTER_EMAIL="release-check@example.invalid",
               UV_TOOL_DIR=str(scratch / "uv-tools"), UV_TOOL_BIN_DIR=str(scratch / "bin"),
               UV_CACHE_DIR=str(scratch / "uv-cache"), PYTHONDONTWRITEBYTECODE="1")
    return env


class Report:
    def __init__(self, output, steps):
        self.output = output
        self.steps = {name: {"name": name, "status": "skipped", "reason": "A prerequisite failed."}
                      for name in steps}
        self.commit = None

    def step(self, name, action):
        try:
            value = action()
        except (CheckError, OSError, ValueError, KeyError) as exc:
            self.steps[name].update(status="failed", reason=str(exc))
            print(f"FAIL {name}. {' '.join(str(exc).splitlines())}", flush=True)
            return None
        self.steps[name].update(status="passed")
        del self.steps[name]["reason"]
        print(f"PASS {name}", flush=True)
        return value

    def command(self, name, argv, cwd, env, *, allowed=(0,), check_output=False, step=None):
        log = self.output / (name.replace("/", "-").replace(" ", "-") + ".txt")
        error_log = log.with_suffix(".stderr.txt")
        with log.open("w") as stdout, error_log.open("w") as stderr:
            self.steps[step or name].setdefault("logs", []).extend([log.name, error_log.name])
            try:
                result = subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                        stdout=stdout, stderr=stderr, timeout=360)
            except subprocess.TimeoutExpired as exc:
                raise CheckError(f"The command timed out. See {log.name} and {error_log.name}.") from exc
        stdout = log.read_text(errors="replace")
        stderr = error_log.read_text(errors="replace")
        problems = output_problems(stdout) + output_problems(stderr) if check_output else []
        if result.returncode not in allowed:
            problems.insert(0, f"The command exited with status {result.returncode}.")
        if problems:
            raise CheckError(" ".join(dict.fromkeys(problems)) + f" See {log.name} and {error_log.name}.")
        return stdout, result.returncode

    def passed(self, name):
        return self.steps[name]["status"] == "passed"

    def print_skipped(self):
        for name, row in self.steps.items():
            if row["status"] == "skipped":
                print(f"FAIL {name}. {row['reason']}", flush=True)

    def result(self, passing=None):
        steps = [dict(row) for row in self.steps.values()]
        for row in steps:
            if row["name"] == passing:
                row["status"] = "passed"
                del row["reason"]
        return {
            "commit": self.commit,
            "status": "passed" if all(row["status"] == "passed" for row in steps) else "failed",
            "steps": steps,
            "output_dir": str(self.output),
        }


def resolve_candidate(source, report, scratch, env):
    path = Path(source).expanduser()
    repo, ref = (path.resolve(), "HEAD") if path.is_dir() else (ROOT, source)
    commit, _ = report.command("candidate", ["git", "rev-parse", "--verify", "--end-of-options",
                                             ref + "^{commit}"], repo, env)
    report.commit = commit.strip()
    return repo


def install_candidate(repo, report, scratch, env, python):
    source = scratch / "candidate"
    for label, argv, cwd in (
        ("source init", ["git", "init", str(source)], scratch),
        ("source fetch", ["git", "fetch", "--no-tags", str(repo), report.commit], source),
        ("source checkout", ["git", "checkout", "--detach", report.commit], source),
    ):
        report.command(label, argv, cwd, env, step="install")
    report.command("install", ["uv", "--no-config", "--no-python-downloads", "tool", "install",
                               "--python", str(python), str(source)], scratch, env)
    launcher = scratch / "bin/buildctl"
    if not launcher.is_file():
        raise CheckError("uv did not install a buildctl launcher.")
    return launcher


def run_fixture(kind, report, scratch, env, launcher, agents):
    repo = scratch / kind
    env = dict(env, BUILDCTL_STATE_DIR=str(scratch / f"{kind}-state"))

    def step(label, action):
        return report.step(f"{kind}/{label}", action)

    def command(label, *argv, allowed=(0,), check=False, owner=None):
        return report.command(f"{kind}/{label}", list(argv), repo, env, allowed=allowed,
                              check_output=check, step=f"{kind}/{owner or label}")

    def cli(label, *argv, **options):
        return command(label, str(launcher), *argv, **options)

    step("fixture", lambda: create_fixture(kind, repo, agents))
    if not report.passed(f"{kind}/fixture"):
        return
    if step("git init", lambda: command("git init", "git", "init", "-b", "main")) is None:
        return

    def commit_fixture():
        command("git name", "git", "config", "user.name", "Release check", owner="initial commit")
        command("git email", "git", "config", "user.email", "release-check@example.invalid",
                owner="initial commit")
        command("git add", "git", "add", ".", owner="initial commit")
        command("initial commit", "git", "commit", "-m", "Add release check fixture")
        return command("initial HEAD", "git", "rev-parse", "HEAD", owner="initial commit")[0].strip()

    base = step("initial commit", commit_fixture)
    if base is None:
        return
    if step("trust init", lambda: cli("trust init", "trust", "init", "--to", base, "--confirm", base)) is None:
        return
    if step("isolation verify", lambda: cli("isolation verify", "isolation", "verify")) is None:
        return

    def run_phase():
        _, exit_code = cli("run", "run", allowed=(0, 2))
        state = json.loads(cli("run status", "status", owner="run")[0])
        if state.get("completed_phases") != [0]:
            raise CheckError("The fixture phase did not complete. See the run and status logs.")
        if exit_code == 2:
            pending = state.get("pending_approval") or {}
            if (state.get("escalation_code"), pending.get("checkpoint"), pending.get("phase")) != (
                    "CHECKPOINT_REQUIRED", "mvp_completion", 0):
                raise CheckError("The run stopped outside the fixture's MVP checkpoint. See the run and status logs.")
            return pending["nonce"]
        return ""

    nonce = step("run", run_phase)

    def settle_checkpoint():
        if nonce:
            cli("checkpoint", "approve", "--nonce", nonce)
            cli("finish run", "run", owner="checkpoint")

    if nonce is not None:
        step("checkpoint", settle_checkpoint)

    def status():
        state = json.loads(cli("status", "status", check=True)[0])
        if state.get("completed_phases") != [0] or state.get("status") != "complete":
            raise CheckError("Status does not show the fixture phase complete.")

    def costs():
        output, _ = cli("costs", "costs", check=True)
        if not all(marker in output for marker in ("codex tokens", "claude tokens", "Reported $")):
            raise CheckError("Costs did not show reported usage from both stand-ins.")

    step("status", status)
    step("costs", costs)
    step("inspect", lambda: cli("inspect", "inspect", check=True))

    def phase_commit():
        head = command("phase commit", "git", "rev-parse", "HEAD")[0].strip()
        parent = command("phase parent", "git", "rev-parse", "HEAD^", owner="phase commit")[0].strip()
        if parent != base:
            raise CheckError("The fixture branch does not have one phase commit on top of the initial commit.")
        return head

    head = step("phase commit", phase_commit)
    if head:
        def verify_receipt():
            output, _ = cli("evidence verify", "evidence", "verify", head, check=True)
            receipt = json.loads(output)
            if (receipt.get("commit") != head or receipt.get("phase") != 0
                    or receipt.get("status") not in {"verified", "verified_with_flags"}):
                raise CheckError("Evidence did not verify a receipt for the fixture phase commit.")

        step("evidence verify", verify_receipt)


def main(argv=None):
    args = arguments(argv)
    if os.environ.get("BUILDCTL_TESTS_IN_GATE") == "1" or os.environ.get("BUILDCTL_GATE_PROCESS") == "1":
        print("Run the release check on the host. It needs to install buildctl and start its own sandbox.")
        return 1
    home = Path.home().resolve()
    projects = ("python", "node", "typescript") if args.with_typescript else ("python", "node")
    if args.with_typescript:
        print("The TypeScript fixture downloads typescript from the npm registry.", flush=True)
    temp_root = Path("/tmp").resolve()
    if temp_root.is_relative_to(home):
        print(f"FAIL temporary folder. {temp_root} is inside the home folder.")
        return 1
    scratch = Path(tempfile.mkdtemp(prefix="buildctl-release-work-", dir=temp_root)).resolve()
    output = Path(tempfile.mkdtemp(prefix="buildctl-release-output-", dir=temp_root)).resolve()
    steps = ["candidate", "Python", "Node", "install", "stand-ins"]
    steps += [f"{kind}/{step}" for kind in projects for step in PROJECT_STEPS]
    if args.project:
        steps += ["project result"]
    if not args.keep:
        steps += ["cleanup"]
    report = Report(output, steps)
    env = host_environment(os.environ, scratch)
    try:
        repo = report.step("candidate", lambda: resolve_candidate(args.source, report, scratch, env))
        python = report.step("Python", lambda: installed_python(env, home))
        report.step("Node", lambda: node_tools(env, home, args.with_typescript))
        if repo and python and report.passed("Node"):
            launcher = report.step("install", lambda: install_candidate(repo, report, scratch, env, python))
            if launcher:
                agents = scratch / "agents"
                report.step("stand-ins", lambda: make_agents(agents, python))
                if report.passed("stand-ins"):
                    for kind in projects:
                        run_fixture(kind, report, scratch, env, launcher, agents)
    finally:
        if not args.keep:
            report.step("cleanup", lambda: shutil.rmtree(scratch))
        else:
            print(f"Kept scratch files at {scratch}", flush=True)
        if args.project:
            def save_project():
                project = args.project.resolve()
                root = report.command("project location", ["git", "rev-parse", "--show-toplevel"],
                                      project, env, step="project result")[0].strip()
                if Path(root).resolve() != project or not (project / "build.yaml").is_file():
                    raise CheckError("--project must name the root of a buildctl project.")
                control = project_control(project, os.environ)
                control.mkdir(parents=True, exist_ok=True, mode=0o700)
                json_file(control / "release-check.json", report.result(passing="project result"))

            report.step("project result", save_project)
        report.print_skipped()
        result = report.result()
        json_file(output / "release-check.json", result)
        print(f"Saved result and command output at {output}", flush=True)
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
