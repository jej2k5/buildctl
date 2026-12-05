"""Launch CLI actions with the package locations selected by the UI."""
from __future__ import annotations

import os
import site
import sys
import tempfile
from collections.abc import Set
from pathlib import Path

import buildctl
from buildctl.supervisor.agents import HOST_AUTH_ENV_ALLOW

CHECKOUT_WARNING = (
    "This UI is running buildctl from the repo folder, not the installed copy. "
    "Pins and approvals may use the wrong version. Start it from another folder."
)

# Load the resolved packages directly, including editable and user installations.
_BOOTSTRAP = """
import importlib.util
import runpy
import sys

user_site, program, kernel_file, program_file, *args = sys.argv[1:]
if user_site:
    sys.path.append(user_site)

def load(name, filename):
    if not filename:
        raise ModuleNotFoundError(f"No module named {name!r}")
    spec = importlib.util.spec_from_file_location(name, filename)
    package = importlib.util.module_from_spec(spec)
    sys.modules[name] = package
    spec.loader.exec_module(package)

sys.argv[:] = [program, *args]
load("buildctl", kernel_file)
if program != "buildctl":
    load(program, program_file)
runpy.run_module(program, run_name="__main__", alter_sys=True)
"""

_ENVIRONMENT = (*HOST_AUTH_ENV_ALLOW, "LC_CTYPE", "TMP", "TEMP", "XDG_STATE_HOME", "container",
                "BUILDCTL_STATE_DIR", "BUILDCTL_DISCOVER_STATE_DIR", "BUILDCTL_GATE_PROCESS",
                "SystemRoot")


def checkout_warning(repo: Path) -> str | None:
    if Path(buildctl.__file__).resolve().is_relative_to(repo.resolve()):
        return CHECKOUT_WARNING
    return None


def command(repo: Path, argv: list[str], program: str) -> list[str]:
    kernel_file = str(Path(buildctl.__file__).resolve())
    program_file = package_file(repo, program) if program != "buildctl" else ""
    user_site = site.getusersitepackages() if site.ENABLE_USER_SITE else ""
    return [sys.executable, "-I", "-B", "-c", _BOOTSTRAP, user_site, program, kernel_file,
            program_file, "--repo", str(repo), *argv]


def package_file(repo: Path, program: str) -> str:
    if program in sys.modules:
        return str(Path(sys.modules[program].__file__).resolve())
    # Optional companions may not have been imported yet. Ignore checkout paths
    # during lookup, while still consulting the interpreter's editable finders.
    repo = repo.resolve()
    site_paths = {Path(path).resolve() for path in site.getsitepackages()}
    if site.ENABLE_USER_SITE:
        site_paths.add(Path(site.getusersitepackages()).resolve())
    paths = []
    for path in sys.path:
        resolved = Path(path).resolve()
        if path and (resolved in site_paths or not resolved.is_relative_to(repo)):
            paths.append(path)
    for finder in sys.meta_path:
        spec = finder.find_spec(program, paths)
        if spec and spec.origin:
            return str(Path(spec.origin).resolve())
    return ""


def working_directory(repo: Path) -> Path:
    repo = repo.resolve()
    temporary = Path(tempfile.gettempdir()).resolve()
    return repo.parent if temporary.is_relative_to(repo) else temporary


def environment(credentials: Set[str] = frozenset()) -> dict[str, str]:
    env = {key: os.environ[key] for key in _ENVIRONMENT if key in os.environ}
    env.update({key: os.environ[key] for key in credentials if key in os.environ})
    for key in ("BUILDCTL_STATE_DIR", "BUILDCTL_DISCOVER_STATE_DIR", "XDG_STATE_HOME",
                "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
        if env.get(key):
            env[key] = str(Path(env[key]).absolute())
    return env
