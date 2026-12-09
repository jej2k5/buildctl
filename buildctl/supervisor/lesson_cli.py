"""Read-only lesson commands for operators."""
from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

from .lesson_files import LessonError
from .lesson_layout import LESSONS_DIR, read_project_lessons


def lessons_command(args: argparse.Namespace, resolve_repository: Callable[[str | None], Path]) -> int:
    explicit = args.lessons_folder is not None
    folder = Path(args.lessons_folder).expanduser() if explicit else resolve_repository(args.repo) / LESSONS_DIR
    lessons = read_project_lessons(folder, optional=not explicit)
    if args.lesson_command == "list":
        for lesson in lessons:
            print(f"{lesson.id}  {lesson.title} ({lesson.kind}, {lesson.status})")
        if not lessons:
            print("No lessons found.")
        return 0
    for lesson in lessons:
        if lesson.id != args.id:
            continue
        print(f"{lesson.id}  {lesson.title} ({lesson.kind}, {lesson.status})")
        print(f"Decided {lesson.decided}" + (f" by {lesson.decided_by}" if lesson.decided_by else ""))
        print(f"Languages: {', '.join(lesson.languages)}")
        print(f"Paths: {', '.join(lesson.paths)}")
        print(f"Roles: {', '.join(lesson.roles)}")
        print(f"Reviewer check: {lesson.check}")
        for item in lesson.evidence:
            print(f"Evidence: {item.project}, phase {item.phase}, {item.kind}, {item.ref}")
        body = "".join(char for char in lesson.body if char in "\n\r\t" or char.isprintable())
        print(f"\n{body.strip()}")
        return 0
    raise LessonError(f"{folder}: no lesson with id {args.id}")
