"""Read-only lesson commands for operators."""
from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from .git import GitManager, GitSafetyError
from .lesson_files import LessonError
from .lesson_measuring import measurement_text, project_measurements
from .phases import load_config
from .lesson_layout import LESSONS_DIR, read_project_lessons


def lessons_command(args: argparse.Namespace, resolve_repository: Callable[[str | None], Path]) -> int:
    explicit = args.lessons_folder is not None
    root = resolve_repository(args.repo) if not explicit or args.repo is not None else None
    folder = Path(args.lessons_folder).expanduser() if explicit else root / LESSONS_DIR
    lessons = read_project_lessons(folder, optional=not explicit)
    if args.lesson_command == "list":
        measurements = {}
        unavailable = None
        if root is not None:
            config_path = root / "build.yaml"
            config = load_config(config_path) if config_path.is_file() else {}
            try:
                measurements = project_measurements(GitManager(root, config), lessons)
            except GitSafetyError:
                unavailable = "Could not read project history. Check the remote address and access."
        if args.json:
            result = {"lessons": [
                {"id": lesson.id, "title": lesson.title, "kind": lesson.kind,
                 "status": lesson.status, "measurement": measurements.get(lesson.id)}
                for lesson in lessons
            ]}
            if unavailable:
                result["measurement_unavailable"] = unavailable
            print(json.dumps(result))
            return 0
        for lesson in lessons:
            print(f"{lesson.id}  {lesson.title} ({lesson.kind}, {lesson.status})")
            if lesson.id in measurements:
                print("  " + measurement_text(measurements[lesson.id]))
        if not lessons:
            print("No lessons found.")
        if unavailable:
            print(f"Measurements unavailable. {unavailable}")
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
