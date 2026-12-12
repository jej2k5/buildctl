"""Read listed projects' history without opening their working trees."""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from .history_fetch import HISTORY_PREFIX, HISTORY_REMOTE_PREFIX, fetch_history
from .lesson_files import LESSON_ID, LessonError
from .lesson_layout import _unique_keys
from .lesson_projects import registry_fetch
from .project_history import ENTRY_PATH, history_text, normalized_remote
from .safety import ensure_safe_relative
from .shared_lesson_fetch import _git


def checked_projects(checkout: Path, records: tuple[dict, ...]) -> list[dict]:
    checked = []
    for record in records:
        project = record["id"]
        if not project.isprintable() or history_text(project) != project:
            raise LessonError("Invalid project identity in projects.json.")
        checked.append({**record, "fetch": registry_fetch(checkout, record["fetch"])})
    return checked


def _safe_path(root: Path, path: str) -> None:
    relative = Path(path)
    try:
        if (not path.isprintable() or not relative.parts or relative.as_posix() != path
                or "\\" in path or any(part.casefold() == ".git" for part in relative.parts)):
            raise ValueError
        ensure_safe_relative(root, path)
    except (ValueError, OSError) as exc:
        raise LessonError("Unsafe path in project history.") from exc


def _read_entry(root: Path, tip: str, path: str, project: str, machine: str,
                phase: int, attempt: int) -> dict:
    raw = _git(root, "show", "--no-textconv", f"{tip}:{path}",
               failure="Could not read a project history entry.")
    try:
        entry = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError) as exc:
        raise LessonError("Invalid JSON in project history.") from exc
    if (not isinstance(entry, dict) or entry.get("project_id") != project
            or entry.get("machine_id") != machine or type(entry.get("phase")) is not int
            or type(entry.get("attempt")) is not int or entry["phase"] != phase
            or entry["attempt"] != attempt or not isinstance(entry.get("findings"), list)):
        raise LessonError("A project history entry does not match its reference or filename.")
    for finding in entry["findings"]:
        if not isinstance(finding, dict):
            raise LessonError("Invalid finding in project history.")
        if (value := finding.get("path")) is not None:
            if not isinstance(value, str):
                raise LessonError("Invalid finding path in project history.")
            _safe_path(root, value)
        if (lesson_id := finding.get("lesson_id")) is not None and (
                not isinstance(lesson_id, str) or not LESSON_ID.fullmatch(lesson_id)):
            raise LessonError("Invalid lesson ID in project history.")
    return entry


def history_entries(root: Path, project: str, prefix: str) -> list[dict]:
    refs = _git(root, "for-each-ref", "--format=%(refname) %(objectname)", prefix,
                failure="Could not list project history references.")
    entries = []
    for row in refs.decode("utf-8", errors="replace").splitlines():
        ref, tip = row.split(" ", 1)
        machine = ref.removeprefix(prefix)
        if (not re.fullmatch(r"[a-f0-9]{32}", machine)
                or not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", tip)):
            raise LessonError("Invalid project history reference.")
        if _git(root, "cat-file", "-t", tip, failure="Could not read a history commit.") != b"commit\n":
            raise LessonError("A project history reference must point to a commit.")
        tree = _git(root, "ls-tree", "-rtz", tip, failure="Could not read the project history tree.")
        for item in tree.split(b"\0")[:-1]:
            metadata, raw_path = item.split(b"\t", 1)
            try:
                path = raw_path.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise LessonError("Unsafe path in project history.") from exc
            _safe_path(root, path)
            if metadata.startswith(b"040000 tree ") and re.fullmatch(r"phase-(0|[1-9][0-9]*)", path):
                continue
            match = ENTRY_PATH.fullmatch(path)
            if not match or not metadata.startswith(b"100644 blob "):
                raise LessonError("Unexpected file in project history.")
            phase, attempt = map(int, match.groups())
            entries.append(_read_entry(root, tip, path, project, machine, phase, attempt))
    return entries


def local_history(root: Path, project: str) -> list[dict]:
    return history_entries(root, project, HISTORY_PREFIX)


def listed_history(state: Path, record: dict) -> tuple[list[dict], list[str]]:
    address = record["fetch"]
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lesson-history-", dir=state) as folder:
        cache = Path(folder)
        _git(cache, "init", "--bare", "--template=", failure="Could not create a project history cache.")
        fetch_history(cache, address)
        entries = history_entries(cache, record["id"], HISTORY_REMOTE_PREFIX)
    _, credentials = normalized_remote(address)
    return entries, credentials
