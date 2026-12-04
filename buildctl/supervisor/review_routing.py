"""Plan review assignments and summarize symbols from the attributed delta."""

from __future__ import annotations

import ast
import hashlib
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .git import GitManager, path_allowed
from .safety import ensure_safe_relative


def route_review(paths: list[str], picks: tuple[str, ...],
                 roster: dict[str, Any]) -> dict[str, list[str]]:
    return {
        path: list(dict.fromkeys(f"specialist:{name}" for name in picks
                                 if path_allowed(path, roster[name]["paths"]))) or ["generalist"]
        for path in paths
    }


def coverage_gaps(changes: tuple[dict[str, Any], ...], coverage: list[dict[str, Any]],
                  routing: dict[str, list[str]]) -> list[str]:
    covered = {(item["path"], item["digest"], item["change_type"]) for item in coverage
               if routing.get(item["path"])}
    return [item["path"] for item in changes
            if (item["path"], item["digest"], item["change_type"]) not in covered]


_SOURCE_SUFFIXES = frozenset({".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"})


def review_outline(git: GitManager, workspace: Path, files: list[dict[str, Any]],
                   base_sha: str) -> list[dict[str, Any]]:
    outline = []
    for item in files:
        path = item["path"]
        symbols = []
        if (Path(path).suffix in _SOURCE_SUFFIXES and item["change_type"] != "renamed"
                and item["content_encoding"] in {"utf-8", "unified_diff", "deleted"}):
            before = git.base_file(base_sha, path) if item.get("previous_digest") else b""
            after = (b"" if item["change_type"] == "deleted"
                     else ensure_safe_relative(workspace, path).read_bytes())
            if ((not item.get("previous_digest") or hashlib.sha256(before).hexdigest() == item["previous_digest"])
                    and (item["change_type"] == "deleted" or hashlib.sha256(after).hexdigest() == item["digest"])):
                symbols = changed_symbols(path, before.decode("utf-8", errors="replace"),
                                          after.decode("utf-8", errors="replace"))
        outline.append({"path": path, "symbols": symbols})
    return outline


def changed_symbols(path: str, before: str, after: str) -> list[str]:
    suffix = Path(path).suffix
    if before == after or suffix not in _SOURCE_SUFFIXES:
        return []
    old_lines, new_lines = before.splitlines(), after.splitlines()
    edits = [entry for entry in SequenceMatcher(None, old_lines, new_lines).get_opcodes()
             if entry[0] != "equal"]
    old_ranges = [(start + 1, end) for _, start, end, _, _ in edits if start < end]
    new_ranges = [(start + 1, end) for _, _, _, start, end in edits if start < end]
    if suffix == ".py":
        return sorted(_python_symbols(before, old_ranges) | _python_symbols(after, new_ranges))
    return sorted(_script_symbols(before, old_ranges) | _script_symbols(after, new_ranges))


def _python_symbols(source: str, ranges: list[tuple[int, int]]) -> set[str]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return set()

    definitions = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    symbols = set()
    pending = [(tree, "")]
    while pending:
        node, prefix = pending.pop()
        if isinstance(node, definitions):
            name = prefix + node.name
            start = min([node.lineno, *(item.lineno for item in node.decorator_list)])
            if any(start <= end and begin <= node.end_lineno for begin, end in ranges):
                symbols.add(name)
            prefix = name + "."
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and not prefix:
            if any(node.lineno <= end and begin <= node.end_lineno for begin, end in ranges):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                symbols.update(target.id for target in targets if isinstance(target, ast.Name))
        pending.extend((child, prefix) for child in ast.iter_child_nodes(node))
    return symbols


_SCRIPT_DECLARATION = re.compile(
    r"^\s*(?:(?:export|default|declare|abstract|async)\s+)*"
    r"(?:(?P<block>function\s*\*?\s+|class\s+|interface\s+|enum\s+)|type\s+|(?:const|let|var)\s+)"
    r"(?P<name>[A-Za-z_$][\w$]*)"
)
_SCRIPT_LITERAL = re.compile(r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`""")


def _script_symbols(source: str, ranges: list[tuple[int, int]]) -> set[str]:
    # Keep line numbers while hiding braces in ordinary comments and literals.
    masked = _SCRIPT_LITERAL.sub(lambda match: re.sub(r"[^\n]", " ", match[0]), source)
    symbols = set()
    blocks: list[tuple[int, str] | None] = []
    for number, line in enumerate(masked.splitlines(), 1):
        declaration = _SCRIPT_DECLARATION.match(line)
        scope_start = -1
        if declaration:
            name = declaration["name"]
            if any(start <= number <= end for start, end in ranges):
                symbols.add(name)
            tail = line[declaration.end():]
            if declaration["block"] or "=>" in tail:
                arrow = tail.find("=>")
                scope_start = line.find("{", declaration.end() + max(0, arrow))
        for brace in re.finditer(r"[{}]", line):
            if brace[0] == "{":
                blocks.append((number, declaration["name"]) if brace.start() == scope_start else None)
            elif blocks:
                block = blocks.pop()
                if block and any(block[0] <= end and start <= number for start, end in ranges):
                    symbols.add(block[1])
    return symbols
