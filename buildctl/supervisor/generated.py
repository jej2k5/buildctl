"""Rebuild declared outputs from the phase base in a disposable workspace."""
from __future__ import annotations

import hashlib
import itertools
import os
import shutil
import stat
import tempfile
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Callable

from .git import GitSafetyError, file_entry, git_file_mode, path_allowed, split_entry
from .safety import contains_secret, ensure_safe_relative, redact

STOP_CODE = "GENERATED_FILE_MISMATCH"


def _output_path(root: Path, relative: str) -> Path:
    target = ensure_safe_relative(root, relative)
    if target.resolve() != target:
        raise ValueError("Generated path goes through a symlink.")
    return target


def _file_stamp(path: Path) -> tuple[int, int, int, int, int] | None:
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    return _stamp(info)


def _stamp(info: os.stat_result) -> tuple[int, int, int, int, int]:
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Generated path must be a regular file.")
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_mode


def _read_rebuilt(root: Path, relative: str) -> tuple[bytes, tuple[int, int, int, int, int]] | None:
    # The command can leave a child running. Open relative to directory descriptors
    # so a concurrent replacement cannot redirect this read through a symlink.
    parts = Path(relative).parts
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        with ExitStack() as stack:
            directory = os.open(root, flags)
            stack.callback(os.close, directory)
            for part in parts[:-1]:
                directory = os.open(part, flags, dir_fd=directory)
                stack.callback(os.close, directory)
            descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(descriptor, "rb") as output:
                stamp = _stamp(os.fstat(output.fileno()))
                return output.read(), stamp
    except FileNotFoundError:
        return None


def _first_difference(agent: bytes, rebuilt: bytes) -> str:
    try:
        left, right = agent.decode("utf-8"), rebuilt.decode("utf-8")
    except UnicodeDecodeError:
        return "The file bytes differ."
    for number, (old, new) in enumerate(itertools.zip_longest(
            left.splitlines(keepends=True), right.splitlines(keepends=True)), 1):
        if old != new:
            if contains_secret((old or "") + "\n" + (new or "")):
                return f"Line {number} differs. [REDACTED: secret-like output]"
            return redact(f"Line {number}\nAgent: {old!r}\nRebuilt: {new!r}", limit=1600)
    return "The file bytes differ."


def _matches_entry(actual: str | None, expected: str | None) -> bool:
    # Older baselines held only bytes.
    if expected is not None and ":" not in expected:
        return split_entry(actual)[1] == expected
    return actual == expected


def output_changed(workspace: Path, relative: str, expected: str | None) -> bool:
    try:
        target = _output_path(workspace.resolve(), relative)
        stamp = _file_stamp(target)
        actual = file_entry(target.read_bytes(), stamp[-1]) if stamp else None
        return not _matches_entry(actual, expected)
    except (OSError, ValueError):
        return True


def rebuild(workspace: Path, runtime: Path, entries: list[dict[str, Any]],
            baseline: dict[str, str], allowed_paths: tuple[str, ...],
            read_base: Callable[[str], bytes],
            run: Callable[[list[str], Path, Path], dict[str, Any]]) -> list[dict[str, Any]]:
    workspace = workspace.resolve()
    paths = {entry["path"] for entry in entries}

    def ignore(directory: str, names: list[str]) -> set[str]:
        parent = Path(directory).relative_to(workspace)
        return {name for name in names if name in {".git", ".factory-runtime"}
                or (parent / name).as_posix() in paths}

    results = []
    for entry in entries:
        relative, argv = entry["path"], entry["command"]
        result = {"gate": "generated_file", "target": relative, "command": argv,
                  "passed": False, "agent_digest": None, "rebuilt_digest": None}
        try:
            target = _output_path(workspace, relative)
            stamp = _file_stamp(target)
            agent = target.read_bytes() if stamp else None
            agent_entry = file_entry(agent, stamp[-1]) if stamp else None
            mode, digest = split_entry(agent_entry)
            if _matches_entry(agent_entry, baseline.get(relative)):
                continue
            if not path_allowed(relative, allowed_paths):
                raise GitSafetyError(f"phase changed unattributed path: {relative}")
            result.update(agent_digest=digest, agent_mode=mode)
            if runtime.is_relative_to(workspace):
                raise ValueError("The rebuild needs a temporary folder outside the phase workspace.")
            with tempfile.TemporaryDirectory(prefix="generated-", dir=runtime) as directory:
                scratch = Path(directory) / "workspace"
                shutil.copytree(workspace, scratch, symlinks=True, ignore=ignore)
                # The Linux backend mounts this directory read-only.
                (scratch / ".git").mkdir()
                for path in sorted(paths & baseline.keys()):
                    restored = _output_path(scratch, path)
                    try:
                        raw = read_base(path)
                    except GitSafetyError as exc:
                        raise ValueError(f"Cannot read phase base for {path}.") from exc
                    base_mode, base_digest = split_entry(baseline[path])
                    if hashlib.sha256(raw).hexdigest() != base_digest or base_mode not in {None, "100644", "100755"}:
                        raise ValueError(f"Cannot restore phase base for {path}.")
                    restored.parent.mkdir(parents=True, exist_ok=True)
                    restored.write_bytes(raw)
                    restored.chmod(0o755 if base_mode == "100755" else 0o644)
                rebuilt = _output_path(scratch, relative)
                before = _file_stamp(rebuilt)
                command_result = run(argv, scratch, Path(directory))
                result["output"] = command_result["output"]
                if command_result.get("environment"):
                    result["environment"] = True
                if command_result["passed"]:
                    output = _read_rebuilt(scratch, relative)
                    if output is None or before == output[1]:
                        result["output"] = "The command did not write the declared file."
                    else:
                        raw, stamp = output
                        rebuilt_mode = git_file_mode(stamp[-1])
                        result.update(rebuilt_digest=hashlib.sha256(raw).hexdigest(), rebuilt_mode=rebuilt_mode)
                        result["passed"] = result["rebuilt_digest"] == digest and rebuilt_mode == mode
                        if result["passed"]:
                            result["output"] = "Rebuilt by the declared command and matched."
                        elif result["rebuilt_digest"] == digest:
                            result["output"] = f"File modes differ. Phase mode {mode}. Rebuilt mode {rebuilt_mode}."
                        else:
                            result["output"] = (_first_difference(agent, raw) if agent is not None
                                                else "The phase removed the declared file.")
                else:
                    result["output"] = "The rebuild command failed. " + result["output"]
        except (OSError, ValueError) as exc:
            result["output"] = redact(str(exc), limit=1600)
        results.append(result)
    return results
