from __future__ import annotations

import hashlib
import json
import locale
import os
import re
import shutil
import subprocess
import sys
import time
import tempfile
import tomllib
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterable

from . import generated
from .git import split_entry
from .isolation import IsolationBackend, IsolationError, IsolationContext, role_temp_dir, sanitized_environment
from .safety import contains_secret, ensure_safe_relative, redact, suppress_ephemeral_artifacts


# Acceptance commands request the provisioned product interpreter with this token. A phase
# whose tests need declared third-party dependencies must use it: the gate sandbox has no
# network, so nothing can be installed once the command is already running.
PYTHON_PLACEHOLDER = "{python}"
PRODUCT_MANIFEST = "pyproject.toml"
PROVISION_TIMEOUT = 900.0

# Node products: acceptance commands request {node}, {npm} or {npx}. Before the gate opens the
# supervisor installs package-lock.json's exact, integrity-pinned packages into an environment
# outside the workspace. The install runs sandboxed (network on, writes confined to that
# environment, the host home denied) because packages such as Prisma fetch engines in their
# install scripts. While the gate commands run, workspace/node_modules links to it; the link is
# removed before the phase delta is taken, so it never counts as an edit.
NODE_PLACEHOLDERS = ("{node}", "{npm}", "{npx}")
NODE_MANIFEST, NODE_LOCKFILE, NODE_MODULES = "package.json", "package-lock.json", "node_modules"
NPM_REGISTRY = "https://registry.npmjs.org/"


@dataclass
class GateResult:
    passed: bool
    details: list[dict[str, Any]]


class ProvisioningError(RuntimeError):
    """The declared product dependency environment could not be built."""


class ProvisioningEnvironmentError(ProvisioningError):
    """A machine problem prevented dependency setup."""


def _provision_failure(target: str, exc: ProvisioningError) -> dict[str, Any]:
    return {"gate": "dependency_provision", "target": target, "passed": False,
            "environment": isinstance(exc, ProvisioningEnvironmentError),
            "output": redact(str(exc), limit=2000)}


# A requirement must constrain its upper end. Any of these operators bounds it; a bare name
# or a lower bound alone resolves to whatever the index happens to serve at install time.
UPPER_BOUND_OPERATORS = ("===", "==", "~=", "<=", "<")
REQUIREMENT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*")


# A direct reference the operator may allow in build.yaml: a pre-built wheel over HTTPS, pinned by
# its hash. It installs without running any project code. Git and source URLs would need building,
# which runs the project's own build backend as the supervisor, outside the sandbox.
ALLOWED_DIRECT_REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\s*@\s*https://\S+\.whl#sha256=[0-9a-f]{64}$")


def _canonical_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirement_specifier(value: str, allowed_references: tuple[str, ...] = ()) -> tuple[str, str]:
    """Split a requirement into its distribution name and version specifier.

    Rejects the direct-reference form (`name @ url`): it names an arbitrary location rather
    than a distribution the index resolves, which is a supply-chain vector. The one exception
    is a hash-pinned wheel the operator listed in `python.direct_references` (governed).
    """
    base = value.split(";", 1)[0].strip()          # drop any environment marker
    if "@" in base:
        if base in allowed_references and ALLOWED_DIRECT_REFERENCE.match(base):
            name = REQUIREMENT_NAME.match(base)
            return name.group(0), "===direct"      # pinned by its hash: treated as bounded
        raise ProvisioningError(
            f"dependency may not use a direct URL reference: {value}. A pre-built wheel pinned by its "
            "sha256 can be allowed in build.yaml under python.direct_references; git and source URLs cannot.")
    match = REQUIREMENT_NAME.match(base)
    if not match:
        raise ProvisioningError(f"dependency is not a valid requirement: {value}")
    remainder = base[match.end():].strip()
    if remainder.startswith("["):                  # extras, e.g. psycopg[binary]
        close = remainder.find("]")
        if close == -1:
            raise ProvisioningError(f"dependency has unterminated extras: {value}")
        remainder = remainder[close + 1:].strip()
    return match.group(0), remainder.replace(" ", "")


def _is_upper_bounded(specifier: str) -> bool:
    """Does any clause of this specifier constrain the upper end?"""
    return any(clause.startswith(UPPER_BOUND_OPERATORS)
               for clause in specifier.split(",") if clause)


def constraint_bounds(text: str) -> set[str]:
    """Names an operator's constraints file bounds from above, canonicalized."""
    bounded = set()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name, specifier = _requirement_specifier(line)
        if _is_upper_bounded(specifier):
            bounded.add(_canonical_name(name))
    return bounded


def product_dependencies(raw: bytes, settings: dict[str, Any] | None = None,
                         constraints: str = "") -> tuple[str, ...]:
    """Read `[project].dependencies` out of the product manifest.

    Parsing only — `tomllib` evaluates no code, so an untrusted agent-authored manifest
    cannot execute anything here. Each requirement is validated as a plain requirement
    string so a manifest cannot smuggle pip options into the install command.

    Every requirement must also be upper-bounded. Phase 11 declared a bare `httpx2` — an
    unpinned distribution that nothing imported, was not the canonical HTTP client, and was
    installed regardless, because this function previously checked syntax and not
    provenance. An unbounded requirement resolves to whatever the index serves at install
    time, so a manifest that passes review once can install different code later.
    """
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ProvisioningError(f"{PRODUCT_MANIFEST} is not valid TOML: {exc}") from exc
    project = data.get("project")
    if not isinstance(project, dict):
        raise ProvisioningError(f"{PRODUCT_MANIFEST} declares no [project] table")
    settings = settings or {}
    declared = project.get("dependencies", [])
    if not isinstance(declared, list):
        raise ProvisioningError("[project].dependencies must be an array of requirement strings")
    declared = list(declared)
    # Test-only dependencies (pytest under a `dev` extra) are installed only when the operator's
    # governed build.yaml names the extra; an agent cannot widen the install by adding one.
    optional = project.get("optional-dependencies", {})
    for extra in settings.get("extras", []):
        group = optional.get(extra) if isinstance(optional, dict) else None
        if not isinstance(group, list):
            raise ProvisioningError(f"python.extras names '{extra}', but [project.optional-dependencies] has no such list")
        declared.extend(group)
    references = tuple(item.strip() for item in settings.get("direct_references", []))
    bounded_by_constraints = constraint_bounds(constraints) if constraints else set()
    requirements: list[str] = []
    for entry in declared:
        if not isinstance(entry, str) or not entry.strip():
            raise ProvisioningError("[project].dependencies must contain non-empty strings")
        value = entry.strip()
        if value.startswith("-"):
            raise ProvisioningError(f"dependency entry may not be a pip option: {value}")
        name, specifier = _requirement_specifier(value, references)
        if not _is_upper_bounded(specifier) and _canonical_name(name) not in bounded_by_constraints:
            raise ProvisioningError(
                f"dependency '{name}' is not upper-bounded: {value!r}. Declare a bound such "
                f"as '{name}>=X,<Y' or '{name}==X.Y.Z' so the resolved distribution cannot "
                f"change between installs, or pin it in the governed python.constraints file.")
        requirements.append(value)
    return tuple(requirements)


def node_lock_packages(raw: bytes) -> int:
    """Validate package-lock.json and return how many packages it pins.

    Every installed package must come from the public npm registry with an integrity hash.
    Git, tarball-URL and file dependencies are refused: like a Python direct URL reference,
    they name an arbitrary location instead of a version the registry resolves.
    """
    try:
        lock = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ProvisioningError(f"{NODE_LOCKFILE} is not valid JSON: {exc}") from exc
    if not isinstance(lock, dict) or not isinstance(lock.get("lockfileVersion"), int) or lock["lockfileVersion"] < 2:
        raise ProvisioningError(f"{NODE_LOCKFILE} must be lockfileVersion 2 or later (npm 7+)")
    packages = lock.get("packages")
    if not isinstance(packages, dict):
        raise ProvisioningError(f"{NODE_LOCKFILE} has no packages table")
    count = 0
    for path, entry in packages.items():
        if path == "" or not isinstance(entry, dict) or entry.get("link") is True:
            continue
        resolved, integrity = entry.get("resolved"), entry.get("integrity")
        if not isinstance(resolved, str) or not resolved.startswith(NPM_REGISTRY):
            raise ProvisioningError(f"{path} does not resolve from the npm registry: {resolved!r}")
        if not isinstance(integrity, str) or not integrity.startswith(("sha512-", "sha384-", "sha256-")):
            raise ProvisioningError(f"{path} has no integrity hash in {NODE_LOCKFILE}")
        count += 1
    return count


def requested_node_tools(commands: list[Iterable[str]]) -> tuple[str, ...]:
    return tuple(token for token in NODE_PLACEHOLDERS
                 if any(token in part for argv in commands for part in argv))


def node_executables(requested: tuple[str, ...]) -> dict[str, str]:
    tools = {}
    home = Path.home().resolve()
    # npm ci needs Node and npm even if the check only requests npx.
    for token in dict.fromkeys((*requested, "{node}", "{npm}")):
        name = token[1:-1]
        found = shutil.which(name)
        if found is None:
            raise ProvisioningEnvironmentError(
                f"{name} was not found on PATH. Install Node outside the home folder and add its bin folder to PATH.")
        path = Path(found).absolute()
        resolved = path.resolve()
        if path.is_relative_to(home) or resolved.is_relative_to(home):
            raise ProvisioningEnvironmentError(
                f"{name} lives under the home folder ({path}, resolves to {resolved}). "
                "The gate sandbox hides that folder. Install Node outside the home folder and update PATH.")
        tools[token] = str(path)
    return tools


def node_tool_problem(commands: list[Iterable[str]]) -> str | None:
    requested = requested_node_tools(commands)
    if requested:
        try:
            node_executables(requested)
        except ProvisioningEnvironmentError as exc:
            return str(exc)
    return None


def product_python() -> Path:
    """The interpreter the product environment is built from, symlinks followed.

    A virtual environment's python is a link back to this file, so the gate sandbox has to be
    able to read it. The macOS and Linux gate sandboxes both hide the operator's home folder.
    """
    return Path(sys.executable).resolve()


def hidden_python_problem(python: Path | None = None) -> str | None:
    """Plain words when the product interpreter sits where the gate sandbox can't run it."""
    python = python or product_python()
    if not python.is_relative_to(Path.home().resolve()):
        return None
    return (f"buildctl is running on a Python inside your home folder ({python}). The sandbox hides "
            f"the home folder, so every check that uses {PYTHON_PLACEHOLDER} would fail. Reinstall "
            f"buildctl on a Python outside it, for example: uv tool install --force --python "
            f"/opt/homebrew/bin/python3 <buildctl source>")


def uses_product_python(commands: Iterable[Iterable[str]]) -> bool:
    return any(PYTHON_PLACEHOLDER in part for argv in commands for part in argv)


def provisioning_environment() -> dict[str, str]:
    """Environment for the supervisor-side dependency install.

    `PIP_CONFIG_FILE` is neutralised deliberately: an operator-level `global.target` in
    pip.conf redirects installs out of the virtual environment and into a shared host
    site-packages, which would both poison the host and leave the gate environment empty.
    `PIP_REQUIRE_VIRTUALENV` turns any residual attempt to install outside the environment
    into a loud failure rather than a silent one.
    """
    allow = ("PATH", "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR", "HOME", "TMPDIR")
    env = {key: os.environ[key] for key in allow if key in os.environ}
    env.update({"PIP_CONFIG_FILE": os.devnull, "PIP_REQUIRE_VIRTUALENV": "1",
                "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONNOUSERSITE": "1"})
    return env


class MechanicalGates:
    def __init__(self, workspace: Path, control_root: Path, authoritative_repo: Path,
                 backend: IsolationBackend, runner: Callable[..., Any] = subprocess.run, *,
                 python: dict[str, Any] | None = None, snapshot: Path | None = None,
                 generated_entries: list[dict[str, Any]] | None = None,
                 baseline: dict[str, str] | None = None,
                 allowed_paths: tuple[str, ...] = (),
                 read_base: Callable[[str], bytes] | None = None,
                 watch_output: Callable[..., AbstractContextManager[None]] | None = None):
        self.workspace, self.control_root, self.authoritative_repo = workspace, control_root, authoritative_repo
        self.watch_output = watch_output
        self.backend, self.runner = backend, runner
        # build.yaml's `python` section, and the trusted snapshot its constraints file is read from.
        self.python, self.snapshot = python or {}, snapshot
        self.generated_entries = generated_entries or []
        self.baseline, self.allowed_paths, self.read_base = baseline or {}, allowed_paths, read_base
        # (manifest digest, interpreter). Rebuilt when the agent edits the manifest between
        # remediation rounds, reused otherwise so one phase installs its dependencies once.
        self._environment: tuple[str, Path] | None = None
        self._node: tuple[str, Path] | None = None

    def _run_provision_tool(self, argv: list[str], **kwargs: Any) -> Any:
        try:
            return self.runner(argv, text=True, capture_output=True, timeout=PROVISION_TIMEOUT, **kwargs)
        except OSError as exc:
            raise ProvisioningEnvironmentError(f"Could not start {argv[0]}: {exc}") from exc

    def product_interpreter(self) -> tuple[Path, tuple[str, ...]]:
        """Build the declared dependency environment and return its interpreter.

        The product package itself is deliberately *not* installed. Installing it would run
        the build backend named in the agent-authored manifest, as the supervisor, outside
        the sandbox. Instead only pre-built wheels are installed — they unpack without
        executing project code — and the source tree is placed on the path with a .pth file.
        """
        manifest = self.workspace / PRODUCT_MANIFEST
        try:
            raw = manifest.read_bytes()
        except OSError as exc:
            raise ProvisioningError(
                f"no product dependency manifest: {PRODUCT_MANIFEST} is missing from the phase "
                f"workspace, so declared dependencies cannot be installed ({exc.strerror})") from exc
        constraints_path = (self.snapshot / self.python["constraints"]) if self.python.get("constraints") and self.snapshot else None
        constraints = constraints_path.read_text() if constraints_path else ""
        digest = hashlib.sha256(raw + constraints.encode()).hexdigest()
        requirements = product_dependencies(raw, self.python, constraints)
        if self._environment and self._environment[0] == digest:
            return self._environment[1], requirements
        problem = hidden_python_problem()
        if problem:
            raise ProvisioningEnvironmentError(problem)
        root = Path(tempfile.mkdtemp(prefix="buildctl-product-env-")).resolve()
        created = self._run_provision_tool([sys.executable, "-m", "venv", str(root)],
                                           env=provisioning_environment())
        if created.returncode:
            raise ProvisioningEnvironmentError(f"could not create the product environment: "
                                    f"{redact((created.stderr or '').strip(), limit=1000)}")
        interpreter = root / "bin" / "python"
        if requirements:
            constraint_args = ["-c", str(constraints_path)] if constraints_path else []
            installed = self._run_provision_tool(
                [str(interpreter), "-m", "pip", "install", "--no-input", "--no-cache-dir",
                 "--only-binary=:all:", *constraint_args, "--", *requirements],
                env=provisioning_environment())
            if installed.returncode:
                detail = (installed.stderr or "").strip() or (installed.stdout or "").strip()
                raise ProvisioningError(f"declared dependencies could not be installed: "
                                        f"{redact(detail, limit=1500)}")
        self._link_product_sources(root)
        self._environment = (digest, interpreter)
        return interpreter, requirements

    def node_environment(self, tools: dict[str, str]) -> tuple[Path, int]:
        """Install the lockfile's packages, sandboxed, and return the node_modules directory."""
        try:
            manifest = (self.workspace / NODE_MANIFEST).read_bytes()
            lockfile = (self.workspace / NODE_LOCKFILE).read_bytes()
        except OSError as exc:
            raise ProvisioningError(f"{NODE_MANIFEST} and {NODE_LOCKFILE} are both required to "
                                    f"provision Node dependencies ({exc.strerror})") from exc
        count = node_lock_packages(lockfile)
        schema = self.workspace / "prisma" / "schema.prisma"
        schema_bytes = schema.read_bytes() if schema.is_file() else b""
        digest = hashlib.sha256(manifest + b"\0" + lockfile + b"\0" + schema_bytes).hexdigest()
        if self._node and self._node[0] == digest:
            return self._node[1], count
        root = Path(tempfile.mkdtemp(prefix="buildctl-node-env-")).resolve()
        project, home = root / "project", root / "home"
        project.mkdir()
        # The Linux backend mounts this directory read-only, as it does for generated checks.
        (project / ".git").mkdir()
        home.mkdir(mode=0o700)
        (project / NODE_MANIFEST).write_bytes(manifest)
        (project / NODE_LOCKFILE).write_bytes(lockfile)
        if schema_bytes:
            (project / "prisma").mkdir()
            (project / "prisma" / "schema.prisma").write_bytes(schema_bytes)
        context = IsolationContext("provision", project, self.control_root, self.authoritative_repo,
                                   output_dir=None, home_dir=home, network_allowed=True,
                                   host_home=Path.home())
        # Empty config files of our own: the operator's .npmrc (registries, tokens) never applies.
        (home / "npmrc-user").write_text(""); (home / "npmrc-global").write_text("")
        npm_env = {"npm_config_userconfig": str(home / "npmrc-user"),
                   "npm_config_globalconfig": str(home / "npmrc-global"),
                   "npm_config_cache": str(home / ".npm"), "npm_config_update_notifier": "false",
                   "npm_config_fund": "false", "npm_config_audit": "false", "CI": "1"}
        steps = [[tools["{npm}"], "ci", "--no-audit", "--no-fund", "--loglevel=error"]]
        if schema_bytes:
            steps.append([str(project / NODE_MODULES / ".bin" / "prisma"), "generate",
                          "--schema", str(project / "prisma" / "schema.prisma")])
        for argv in steps:
            with role_temp_dir(context, phase_workspace=self.workspace) as launch_context:
                env = sanitized_environment("provision", home=home, temp_dir=launch_context.temp_dir)
                env.update(npm_env)
                try:
                    command = self.backend.command(argv, launch_context)
                except IsolationError as exc:
                    raise ProvisioningEnvironmentError(f"Could not start the setup sandbox: {exc}") from exc
                completed = self._run_provision_tool(command, cwd=project, env=env)
            launch = self.backend.launch_failure(completed.returncode, completed.stderr or "")
            if launch and (argv[0] == tools["{npm}"] or Path(argv[0]).is_file()):
                raise ProvisioningEnvironmentError(f"The sandbox could not start {argv[0]}: {launch}")
            if completed.returncode:
                detail = (completed.stderr or "").strip() or (completed.stdout or "").strip()
                raise ProvisioningError(f"{' '.join(Path(argv[0]).name.split()) } {argv[1]} failed: "
                                        f"{redact(detail, limit=1500)}")
        modules = project / NODE_MODULES
        if not modules.is_dir():
            if count:
                raise ProvisioningError("npm ci finished without producing node_modules")
            # A lockfile with no packages: npm ci succeeds and writes nothing. That is an empty
            # install, not a failed one, so checks such as `{node} --test` can still run.
            modules.mkdir()
        self._node = (digest, modules)
        return modules, count

    def _link_product_sources(self, root: Path) -> None:
        """Put the workspace source tree on the environment's path without building it."""
        source = (self.workspace / "src").resolve()
        if not source.is_dir():
            return
        for site_packages in sorted((root / "lib").glob("python*/site-packages")):
            (site_packages / "_buildctl_product_src.pth").write_text(f"{source}\n")

    def run(self, phase: Any, timeout: float) -> GateResult:
        with tempfile.TemporaryDirectory(prefix="buildctl-gate-runtime-") as directory:
            return self._run(phase, timeout, Path(directory).resolve())

    def _run(self, phase: Any, timeout: float, runtime: Path) -> GateResult:
        details: list[dict[str, Any]] = []
        isolated_home = runtime / "home"
        isolated_home.mkdir(mode=0o700)
        state_before = _digest_if_exists(self.control_root / "state.json")
        # Provisioning runs before the command deadline opens, so a slow dependency install
        # cannot consume the time budget the acceptance tests are entitled to.
        commands = [*phase.commands]
        commands.extend(entry["command"] for entry in self.generated_entries
                        if generated.output_changed(self.workspace, entry["path"],
                                                    self.baseline.get(entry["path"])))
        interpreter: Path | None = None
        if uses_product_python(commands):
            try:
                interpreter, requirements = self.product_interpreter()
                details.append({"gate": "dependency_provision", "target": PRODUCT_MANIFEST,
                                "passed": True,
                                "output": f"installed {len(requirements)} declared dependencies"})
            except ProvisioningError as exc:
                details.append(_provision_failure(PRODUCT_MANIFEST, exc))
        node_tools: dict[str, str] | None = None
        node_link: Path | None = None
        requested = requested_node_tools(commands)
        if requested and not any(item.get("environment") for item in details):
            try:
                tools = node_executables(requested)
                modules, count = self.node_environment(tools)
                link = self.workspace / NODE_MODULES
                if link.exists() or link.is_symlink():
                    raise ProvisioningError(f"the workspace already has {NODE_MODULES}; it must "
                                            f"come from the lockfile, not the repository")
                link.symlink_to(modules, target_is_directory=True)
                node_link, node_tools = link, tools
                details.append({"gate": "dependency_provision", "target": NODE_LOCKFILE, "passed": True,
                                "output": f"installed {count} locked packages"})
            except ProvisioningError as exc:
                details.append(_provision_failure(NODE_LOCKFILE, exc))
        try:
            if not any(item.get("environment") for item in details):
                self._run_checks(phase, timeout, details, interpreter, node_tools, runtime, isolated_home)
        finally:
            if node_link is not None and node_link.is_symlink():
                node_link.unlink()
        state_after = _digest_if_exists(self.control_root / "state.json")
        if state_before != state_after:
            raise RuntimeError("acceptance gate mutated canonical state")
        return GateResult(bool(details) and all(item["passed"] for item in details), details)

    def _run_checks(self, phase: Any, timeout: float, details: list[dict[str, Any]],
                    interpreter: Path | None, node_tools: dict[str, str] | None,
                    runtime: Path, isolated_home: Path) -> None:
        deadline = time.monotonic() + max(0.01, timeout)
        for required in phase.required_files:
            try:
                target = ensure_safe_relative(self.workspace, required)
                passed = target.is_file() and target.stat().st_size > 0 and not target.is_symlink()
            except (ValueError, OSError):
                passed = False
            details.append({"gate": "required_file", "target": required, "passed": passed})
        rebuilt = []
        if self.generated_entries:
            if self.read_base is None:
                raise ValueError("Generated checks require a phase base.")

            def rebuild_command(argv: list[str], scratch: Path, output: Path) -> dict[str, Any]:
                home = output / "home"
                home.mkdir(mode=0o700)
                return self._run_command(argv, scratch, output, home, deadline, interpreter, node_tools,
                                         source_workspace=self.workspace)

            rebuilt = generated.rebuild(self.workspace, runtime, self.generated_entries,
                                        self.baseline, self.allowed_paths, self.read_base, rebuild_command)
            details.extend(rebuilt)
            if any(not item["passed"] for item in rebuilt):
                return
        for argv in phase.commands:
            details.append(self._run_command(list(argv), self.workspace, runtime, isolated_home,
                                             deadline, interpreter, node_tools))

        # Acceptance commands must leave generated files in the state that was checked.
        checked = {item["target"]: item for item in rebuilt}
        for entry in self.generated_entries:
            path = entry["path"]
            record = checked.get(path)
            expected = self.baseline.get(path)
            if record:
                expected = f"{record['agent_mode']}:{record['agent_digest']}"
            if generated.output_changed(self.workspace, path, expected):
                if record is None:
                    record = {"gate": "generated_file", "target": path, "command": entry["command"],
                              "agent_digest": split_entry(expected)[1], "rebuilt_digest": None}
                    details.append(record)
                record.update(passed=False, output="The acceptance commands changed the file after the rebuild check.")

    def _run_command(self, argv: list[str], workspace: Path, runtime: Path, home: Path, deadline: float,
                     interpreter: Path | None, node_tools: dict[str, str] | None, *,
                     source_workspace: Path | None = None) -> dict[str, Any]:
        result = {"gate": "command", "target": argv, "passed": False}
        resolved = _resolve_command(argv, interpreter, node_tools)
        if resolved is None:
            return {**result, "output": "product dependency environment unavailable"}
        context = IsolationContext("gate", workspace, self.control_root, self.authoritative_repo,
                                   output_dir=runtime, home_dir=home, network_allowed=False,
                                   host_home=Path.home(), source_workspace=source_workspace)
        with role_temp_dir(context) as launch_context:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {**result, "output": "TIMEOUT"}
            env = suppress_ephemeral_artifacts(sanitized_environment("gate", home=home,
                                                                   temp_dir=launch_context.temp_dir))
            if source_workspace is not None:
                env["PYTHONPATH"] = str(workspace / "src")
            try:
                command = self.backend.command(resolved, launch_context)
                completed = self._capture_command(command, workspace, runtime, max(0.01, remaining), env)
            except subprocess.TimeoutExpired:
                return {**result, "output": "TIMEOUT"}
            except (OSError, IsolationError) as exc:
                return {**result, "environment": True,
                        "output": redact(f"Could not start the check: {exc}", limit=1600)}
        launch = self.backend.launch_failure(completed.returncode, completed.stderr or "")
        if launch:
            return {**result, "environment": True,
                    "output": redact(f"The sandbox could not start this check, so its code never ran: {launch}",
                                     limit=2000)}
        raw = completed.stdout + completed.stderr
        if contains_secret(raw):
            return {**result, "output": "[REDACTED: secret-like output]"}
        return {**result, "passed": completed.returncode == 0, "output": redact(raw, limit=2000)}

    def _capture_command(self, command: list[str], workspace: Path, runtime: Path, timeout: float,
                         env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        if self.watch_output is None or self.runner is not subprocess.run:
            return self.runner(command, cwd=workspace, text=True, capture_output=True, timeout=timeout, env=env)
        with (tempfile.TemporaryFile(dir=runtime) as stdout, tempfile.TemporaryFile(dir=runtime) as stderr,
              self.watch_output(stdout, stderr)):
            completed = self.runner(command, cwd=workspace, stdout=stdout, stderr=stderr, timeout=timeout, env=env)
            return subprocess.CompletedProcess(command, completed.returncode,
                                               _captured_text(stdout), _captured_text(stderr))


def _captured_text(stream: BinaryIO) -> str:
    stream.seek(0)
    # Match subprocess.run(text=True) decoding and universal newlines.
    encoding = "utf-8" if sys.flags.utf8_mode else locale.getencoding()
    return stream.read().decode(encoding).replace("\r\n", "\n").replace("\r", "\n")


def _resolve_command(argv: list[str], interpreter: Path | None,
                     node_tools: dict[str, str] | None = None) -> list[str] | None:
    """Substitute the provisioned interpreter, or refuse the command outright.

    Plain string replacement rather than str.format, so a command containing unrelated
    braces cannot raise KeyError or be reinterpreted as a format field.
    """
    if any(token in part for part in argv for token in NODE_PLACEHOLDERS):
        if node_tools is None:
            return None
        resolved = list(argv)
        for token, path in node_tools.items():
            resolved = [part.replace(token, path) for part in resolved]
        argv = resolved
    if not any(PYTHON_PLACEHOLDER in part for part in argv):
        return argv
    if interpreter is None:
        return None
    return [part.replace(PYTHON_PLACEHOLDER, str(interpreter)) for part in argv]


def _digest_if_exists(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def write_gate_result(path: Path, result: GateResult, metadata: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**metadata, "passed": result.passed, "details": result.details}, indent=2) + "\n")
