"""Read shared lesson files from a temporary bare Git cache."""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .history_fetch import GitSafetyError, fetch_address, safe_fetch
from .lesson_files import SHARED_ID, Lesson, LessonError, parse_lesson
from .lesson_layout import LESSONS_DIR, PROJECTS_FILE, _unique_keys, validate_registry
from .safety import ensure_safe_relative


def _git(root: Path, *args: str, failure: str) -> bytes:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    result = subprocess.run(
        ["git", "--no-replace-objects", "-c", "core.hooksPath=/dev/null", *args],
        cwd=root, env=env, capture_output=True,
    )
    if result.returncode:
        raise LessonError(failure)
    return result.stdout


@contextmanager
def _cache(root: Path, source: str):
    address = fetch_address(root, source)
    with tempfile.TemporaryDirectory(prefix="buildctl-shared-fetch-") as directory:
        cache = Path(directory)
        _git(cache, "init", "--bare", "--template=", failure="Could not create the shared lesson Git cache.")
        yield cache, address


def source_head(root: Path, source: str) -> str:
    with _cache(root, source) as (cache, address):
        try:
            safe_fetch(cache, address, "HEAD:refs/buildctl/shared-head")
        except GitSafetyError as exc:
            raise LessonError("Could not check the shared repository's HEAD. Check the source address and access.") from exc
        return _git(cache, "rev-parse", "refs/buildctl/shared-head",
                    failure="Could not read the shared repository's HEAD.").decode("ascii").strip()


def _tree_paths(cache: Path, commit: str) -> list[str]:
    tree = _git(cache, "ls-tree", "-rtz", commit, failure="Could not read the pinned shared lesson tree.")
    paths = []
    for entry in tree.split(b"\0")[:-1]:
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, _ = metadata.split()
        try:
            path = raw_path.decode("utf-8")
            ensure_safe_relative(cache, path)
        except ValueError as exc:
            raise LessonError("Unsafe path in the shared lesson repository.") from exc
        if kind == b"tree" and path == LESSONS_DIR:
            continue
        if kind != b"blob" or mode not in {b"100644", b"100755"}:
            raise LessonError(f"Shared repository entry {path!r} must be a regular file.")
        if path != PROJECTS_FILE and not re.fullmatch(rf"{LESSONS_DIR}/{SHARED_ID}\.md", path):
            raise LessonError(f"Shared repository entry {path!r} is outside the lesson layout.")
        paths.append(path)
    return paths


def fetch_shared_lessons(root: Path, pin: dict) -> tuple[Lesson, ...]:
    commit = pin["commit"]
    with _cache(root, pin["source"]) as (cache, address):
        try:
            safe_fetch(cache, address, f"{commit}:refs/buildctl/shared-pin")
        except GitSafetyError as exc:
            raise LessonError("Could not fetch the pinned shared lesson commit. Check the commit and source.") from exc
        resolved = _git(cache, "rev-parse", f"{commit}^{{commit}}",
                        failure="The shared lesson pin must name a commit.").decode("ascii").strip()
        if resolved != commit:
            raise LessonError("The shared lesson pin must name the exact commit.")
        lessons = []
        for name in _tree_paths(cache, commit):
            path = Path(name)
            raw = _git(cache, "show", f"{commit}:{name}", failure=f"Could not read shared file {name!r}.")
            if name == PROJECTS_FILE:
                try:
                    records = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
                except ValueError as exc:
                    raise LessonError("Shared projects.json must contain valid UTF-8 JSON.") from exc
                validate_registry(path, records)
                continue
            lesson = parse_lesson(path, raw)
            if lesson.id != path.stem:
                raise LessonError(f"{name}: lesson ID must match the filename.")
            lessons.append(lesson)
        return tuple(lessons)
