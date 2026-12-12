"""Project and shared repository layouts for lesson files."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .lesson_files import LOCAL_ID, SHARED_ID, SHORT_NAME, Lesson, LessonError, read_lesson

LESSONS_DIR = "lessons"
SHARED_DIR = "shared"
RETIRED_DIR = "retired"
SOURCE_FILE = "source.json"
PROJECTS_FILE = "projects.json"
RETIREMENT_SUFFIX = ".json"
FULL_COMMIT = re.compile(r"[0-9a-f]{40}")


def shared_settings(config: dict, root: Path) -> dict | None:
    from .history_fetch import GitSafetyError, fetch_address

    lessons = config.get("lessons", {})
    if not isinstance(lessons, dict):
        raise LessonError("lessons must be an object in build.yaml")
    if lessons.keys() - {"name", "draft", "shared"}:
        raise LessonError("Unknown field in lessons. Use name, draft or shared.")
    if "shared" not in lessons:
        return None
    shared = lessons["shared"]
    if not isinstance(shared, dict) or shared.keys() != {"source", "commit"}:
        raise LessonError("lessons.shared must contain only source and commit.")
    if not isinstance(shared["commit"], str) or not FULL_COMMIT.fullmatch(shared["commit"]):
        raise LessonError("lessons.shared.commit must be a full 40-character commit SHA.")
    if not isinstance(shared["source"], str) or not shared["source"].strip():
        raise LessonError("lessons.shared.source must be a Git address.")
    try:
        fetch_address(root, shared["source"])
    except GitSafetyError as exc:
        raise LessonError("Shared lesson addresses must use HTTPS, SSH or a local path. "
                          "The address cannot start with a dash.") from exc
    return shared


def draft_settings(config: dict) -> dict | None:
    from .budget import valid_amount

    lessons = config.get("lessons", {})
    if not isinstance(lessons, dict) or "draft" not in lessons:
        return None
    draft = lessons["draft"]
    if not isinstance(draft, dict) or set(draft) != {"command", "cost_usd"}:
        raise LessonError("lessons.draft must contain command and cost_usd.")
    command = draft["command"]
    if (not isinstance(command, list) or len(command) not in (1, 3)
            or not all(isinstance(part, str) and part.strip() and "\0" not in part for part in command)
            or Path(command[0]).name != "claude" or command[0].startswith("-")
            or (len(command) == 3 and (command[1] != "--model"
                                       or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]*", command[2])))):
        raise LessonError("lessons.draft.command accepts only the Claude CLI path and optional --model NAME.")
    if not valid_amount(draft["cost_usd"]):
        raise LessonError("lessons.draft.cost_usd must be a finite, nonnegative dollar amount.")
    return draft


def configured_project_name(config: dict) -> str | None:
    configured = config.get("lessons", {})
    if not isinstance(configured, dict):
        raise LessonError("lessons must be an object in build.yaml")
    if "name" not in configured:
        return None
    name = configured["name"]
    if not isinstance(name, str) or not re.fullmatch(SHORT_NAME, name):
        raise LessonError("lessons.name must start with a lowercase letter or digit and use only lowercase letters, digits and dashes")
    return name


def project_short_name(config: dict, project_id: str) -> str:
    name = configured_project_name(config)
    if name is not None:
        return name
    default = project_id.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git").lower()
    if not re.fullmatch(SHORT_NAME, default):
        raise LessonError("the project id cannot supply a short name. Set lessons.name in build.yaml")
    return default


def _entries(folder: Path, *, optional: bool = False) -> list[Path]:
    if folder.is_symlink():
        raise LessonError(f"{folder}: expected a regular directory")
    try:
        return sorted(folder.iterdir())
    except FileNotFoundError as exc:
        if optional:
            return []
        raise LessonError(f"{folder}: folder does not exist") from exc
    except OSError as exc:
        raise LessonError(f"{folder}: cannot read lesson folder: {exc.strerror}") from exc


def _file(path: Path) -> None:
    if path.is_symlink() or not path.is_file():
        raise LessonError(f"{path}: expected a regular file")


def _json(path: Path):
    _file(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
    except (OSError, ValueError) as exc:
        raise LessonError(f"{path}: cannot read record: {exc}") from exc


def _unique_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate field {key}")
        result[key] = value
    return result


def _add(path: Path, pattern: str, lessons: dict[str, Lesson]) -> None:
    if path.suffix != ".md" or not re.fullmatch(pattern, path.stem):
        raise LessonError(f"{path}: unexpected entry in lesson folder")
    _file(path)
    lesson = read_lesson(path)
    if lesson.id in lessons:
        raise LessonError(f"{path}: duplicate lesson id {lesson.id}")
    if lesson.id != path.stem:
        raise LessonError(f"{path}: id {lesson.id} must match the filename")
    lessons[lesson.id] = lesson


def _retirements(folder: Path) -> set[str]:
    retired = set()
    for path in _entries(folder):
        if path.suffix != RETIREMENT_SUFFIX or not re.fullmatch(SHARED_ID, path.stem):
            raise LessonError(f"{path}: unexpected retirement record")
        record = _json(path)
        if (not isinstance(record, dict) or record.keys() != {"id", "reason"}
                or record["id"] != path.stem or not isinstance(record["reason"], str)
                or not record["reason"].strip()):
            raise LessonError(f"{path}: retirement record needs a matching id and a reason")
        retired.add(path.stem)
    return retired


def shared_source(folder: Path) -> dict | None:
    path = folder / SHARED_DIR / SOURCE_FILE
    if folder.is_symlink() or path.parent.is_symlink():
        raise LessonError(f"{path.parent}: symlinks are not allowed in the lesson folder")
    if not path.exists() and not path.is_symlink():
        return None
    record = _json(path)
    if (not isinstance(record, dict) or record.keys() != {"source", "commit"}
            or not all(isinstance(value, str) for value in record.values())
            or not record["source"].strip() or not FULL_COMMIT.fullmatch(record["commit"])):
        raise LessonError(f"{path}: source record needs a source and full commit")
    return record


def read_project_lessons(folder: Path, *, optional: bool = False) -> tuple[Lesson, ...]:
    lessons: dict[str, Lesson] = {}
    retired = set()
    for path in _entries(folder, optional=optional):
        if path.name == SHARED_DIR:
            shared_source(folder)
            for shared in _entries(path):
                if shared.name != SOURCE_FILE:
                    _add(shared, SHARED_ID, lessons)
        elif path.name == RETIRED_DIR:
            retired = _retirements(path)
        else:
            _add(path, LOCAL_ID, lessons)
    return tuple(lessons[key] for key in sorted(lessons) if key not in retired)


def validate_shared_repository(root: Path) -> tuple[tuple[Lesson, ...], tuple[dict, ...]]:
    """Read the shared lesson directory and project registry."""
    # Git's own metadata is outside the lesson repository format.
    for path in _entries(root):
        if path.name not in {".git", LESSONS_DIR, PROJECTS_FILE}:
            raise LessonError(f"{path}: unexpected entry in shared lesson repository")
    lessons: dict[str, Lesson] = {}
    for path in _entries(root / LESSONS_DIR, optional=True):
        _add(path, SHARED_ID, lessons)
    return tuple(lessons.values()), read_project_registry(root)


def read_project_registry(root: Path) -> tuple[dict, ...]:
    registry = root / PROJECTS_FILE
    if not registry.exists() and not registry.is_symlink():
        return ()
    return validate_registry(registry, _json(registry))


def validate_registry(registry: Path, records: object) -> tuple[dict, ...]:
    if not isinstance(records, list):
        raise LessonError(f"{registry}: expected a list of projects")
    names = set()
    ids = set()
    fields = {"id", "name", "fetch", "label"}
    for record in records:
        if (not isinstance(record, dict) or record.keys() != fields
                or not all(isinstance(value, str) and value.strip() for value in record.values())):
            raise LessonError(f"{registry}: each project needs id, name, fetch and label")
        name = record["name"]
        if not re.fullmatch(SHORT_NAME, name):
            raise LessonError(f"{registry}: invalid project name {name}")
        if name in names:
            raise LessonError(f"{registry}: duplicate project name {name}")
        if record["id"] in ids:
            raise LessonError(f"{registry}: this project is already on the list")
        names.add(name)
        ids.add(record["id"])
    return tuple(records)
