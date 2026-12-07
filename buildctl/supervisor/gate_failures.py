"""Compare consecutive gate failures and identify paths named in their output."""
from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path
from typing import Any

from .git import path_allowed


# Keep the path inside a temporary directory so failures in different files still differ.
TEMP_ROOT = re.compile(
    r"(?<![\w./-])/(?:private/)?(?:var/folders/[^/\s]+/[^/\s]+/T|tmp|var/tmp)/"
    r"(?:buildctl-(?:gate-runtime|role|phase-\d+|product-env|node-env)-[\w-]+"
    r"|pytest-of-[\w-]+/pytest-\d+|tmp[a-z0-9_]{8}|[\w.-]+(?=/))(?=/|[\s'\":,)]|$)"
)
TEMP_CHILD = re.compile(
    r"(?<=<temp>/)(?:tmp[a-z0-9_]{8}|buildctl-role-[\w-]+|generated-[a-z0-9_]{8})(?=/|[\s'\":,)]|$)"
)
TIMING = re.compile(
    r"(?:(?<=\bin )|(?<=\btook )|(?<=\btime=))\d+(?:\.\d+)?\s*(?:ms|s|seconds?)\b"
)
QUOTED_PATH = re.compile(r"""\bFile ["']([^"'\n]+)["']""")
FILE_TOKEN = re.compile(r"(?<![\w./-])[\w./-]+\.[a-zA-Z0-9]+(?=[:\s'\",)\]]|$)")


def _failed(gate: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in gate["details"] if not item["passed"]]


def _normalize(output: str) -> str:
    output = TEMP_ROOT.sub("<temp>", output)
    output = TEMP_CHILD.sub("<temp>", output)
    return TIMING.sub("<time>", output)


def _signature(items: list[dict[str, Any]]) -> list[str]:
    return sorted(json.dumps({
        "gate": item["gate"],
        "target": item["target"],
        "output": _normalize(item.get("output", "")),
    }, sort_keys=True) for item in items)


def same_failures(previous: dict[str, Any], current: dict[str, Any]) -> bool:
    if previous["passed"] or current["passed"]:
        return False
    old, new = _failed(previous), _failed(current)
    return old == new or _signature(old) == _signature(new)


def failure_detail(gate: dict[str, Any], workspace: Path, allowed: tuple[str, ...]) -> str:
    targets = []
    outside = set()
    workspace_roots = (workspace, workspace.resolve())
    for failed in _failed(gate):
        target = failed["target"]
        targets.append(shlex.join(target) if isinstance(target, list) else target)
        output = failed.get("output", "")
        quoted = set(QUOTED_PATH.findall(output))
        for name in quoted | set(FILE_TOKEN.findall(output)):
            path = Path(os.path.normpath(name))
            if path.is_absolute():
                root = next((root for root in workspace_roots if path.is_relative_to(root)), None)
                if root is None:
                    continue
                path = path.relative_to(root)
            if ".." not in path.parts and (name in quoted or len(path.parts) > 1 or (workspace / path).is_file()):
                relative = path.as_posix()
                if not path_allowed(relative, allowed):
                    outside.add(relative)
    detail = "The last fix round did not change the failure."
    if targets:
        detail += " The failing checks were " + ", ".join(dict.fromkeys(targets)) + "."
    if outside:
        detail += " These files are outside the phase's allowed paths."
        detail += " The phase may not be able to fix " + ", ".join(sorted(outside)) + "."
    return detail
