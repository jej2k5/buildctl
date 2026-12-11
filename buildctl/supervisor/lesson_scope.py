"""Work out which lessons apply to a role and its work."""
from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath

from .documentation import matches
from .lesson_files import Lesson

LANGUAGE_BY_EXTENSION = {
    ".py": "python", ".pyi": "python",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".go": "go", ".rs": "rust", ".sql": "sql", ".md": "markdown", ".markdown": "markdown",
    ".sh": "shell", ".bash": "shell", ".zsh": "shell",
    ".html": "html", ".css": "css", ".json": "json", ".yaml": "yaml", ".yml": "yaml",
    ".toml": "toml", ".java": "java", ".rb": "ruby", ".php": "php", ".swift": "swift",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cs": "csharp", ".kt": "kotlin",
}


def _languages(paths: Iterable[str]) -> frozenset[str]:
    extensions = (PurePosixPath(path).suffix.lower() for path in paths if not path.endswith("/"))
    return frozenset(LANGUAGE_BY_EXTENSION[ext] for ext in extensions if ext in LANGUAGE_BY_EXTENSION)


def phase_languages(allowed_paths: Iterable[str], changed_files: Iterable[str]) -> frozenset[str]:
    return _languages((*allowed_paths, *changed_files))


def project_paths(root: Path) -> Iterable[str]:
    for folder, directories, files in os.walk(root):
        if ".git" in directories:
            directories.remove(".git")
        for filename in files:
            path = Path(folder) / filename
            if path.is_file() and not path.is_symlink():
                yield path.relative_to(root).as_posix()


def project_languages(root: Path) -> frozenset[str]:
    return _languages(project_paths(root))


def matching_lessons(lessons: Iterable[Lesson], role: str, languages: Iterable[str],
                     paths: Iterable[str], *,
                     path_matches: Callable[[str, tuple[str, ...]], bool] = matches,
                     extra_role: str | None = None) -> tuple[Lesson, ...]:
    languages = frozenset(languages)
    paths = tuple(paths)
    return tuple(
        lesson for lesson in lessons
        if lesson.status == "active" and (role in lesson.roles or extra_role in lesson.roles)
        and ("any" in lesson.languages or not languages.isdisjoint(lesson.languages))
        and ("any" in lesson.paths or "**" in lesson.paths or any(path_matches(path, lesson.paths) for path in paths))
    )
