"""Operator commands for the project's pinned shared lesson copy."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .documentation import matches
from .lesson_files import LessonError
from .lesson_layout import LESSONS_DIR, SHARED_DIR, SOURCE_FILE, read_project_lessons, shared_settings, shared_source
from .lesson_pending import PendingLessons
from .lesson_scope import phase_languages, project_paths
from .phases import load_config
from .safety import ensure_safe_relative
from .shared_lesson_fetch import fetch_shared_lessons, source_head
from .state import StateStore, SupervisorLocked


def sync_shared(root: Path, control_root: Path, *, dry_run: bool = False) -> None:
    if os.environ.get("BUILDCTL_SUBPROCESS_ROLE") or os.environ.get("BUILDCTL_GATE_PROCESS") == "1":
        raise LessonError("Only an operator can change lessons.")
    store = StateStore(control_root)
    if store.directory.is_relative_to(root):
        raise LessonError("Choose a buildctl control folder outside the project.")
    if dry_run:
        print("Dry run. No shared lessons changed.")
        return
    try:
        with store.lock_when_stopped():
            _sync_stopped(root, PendingLessons(store.directory))
    except SupervisorLocked as exc:
        raise LessonError("The supervisor is busy. Sync shared lessons after it stops.") from exc


def _sync_stopped(root: Path, pending: PendingLessons) -> None:
    pin = shared_settings(load_config(root / "build.yaml"), root)
    if pin is None:
        raise LessonError("Set a shared lesson source and commit in build.yaml before syncing.")
    folder = ensure_safe_relative(root, LESSONS_DIR)
    target = ensure_safe_relative(root, f"{LESSONS_DIR}/{SHARED_DIR}")
    read_project_lessons(folder, optional=True)
    lessons = fetch_shared_lessons(root, pin)
    paths = tuple(path for path in project_paths(root) if not path.startswith(LESSONS_DIR + "/"))
    languages = phase_languages(paths, ())
    selected = {
        lesson.id + ".md": lesson.raw for lesson in lessons
        if lesson.status == "active"
        and ("any" in lesson.languages or not languages.isdisjoint(lesson.languages))
        and ("any" in lesson.paths or "**" in lesson.paths or any(matches(path, lesson.paths) for path in paths))
    }
    files = {**selected, SOURCE_FILE: (json.dumps(pin, sort_keys=True, indent=2) + "\n").encode()}
    if target.exists() and {path.name: path.read_bytes() for path in target.iterdir()} == files:
        print("The shared lesson copy already matches the pin.")
        return
    # Stage on the same filesystem. The guard is recorded before publishing the copy.
    with tempfile.TemporaryDirectory(prefix=".buildctl-shared-", dir=root) as directory:
        backup = Path(directory) / "previous"
        staged = Path(directory) / SHARED_DIR
        staged.mkdir()
        for name, raw in files.items():
            (staged / name).write_bytes(raw)
        pending.mark_changed(pending.read())
        folder.mkdir(exist_ok=True)
        if target.exists():
            target.rename(backup)
        try:
            staged.rename(target)
        except OSError:
            if backup.exists():
                backup.rename(target)
            raise
    print(f"Copied {len(selected)} shared lesson(s). Commit the changes and pin the new commit with buildctl trust init.")


def show_shared_status(root: Path) -> None:
    pin = shared_settings(load_config(root / "build.yaml"), root)
    copy = shared_source(root / LESSONS_DIR)
    if copy is None:
        print("Shared lesson copy is missing. Run buildctl lessons sync after setting the pin.")
    elif copy == pin:
        print("Shared lesson copy matches the pin.")
    else:
        print(f"Shared lesson copy is off its pin. The copy records {copy['commit']}. Run buildctl lessons sync.")
    if pin is None:
        print("No shared lesson pin is set in build.yaml.")
        return
    head = source_head(root, pin["source"])
    if head == pin["commit"]:
        print(f"Shared lesson pin is in step with the source at {head}.")
    else:
        print(f"Shared lesson pin is behind the source. The pin is {pin['commit']}. The source is at {head}.")
