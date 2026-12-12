"""Keep approved additions outside the project until the operator applies them."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from .lesson_files import LOCAL_ID, SHARED_ID, Lesson, LessonError, parse_lesson
from .lesson_layout import LESSONS_DIR, _json, read_project_lessons, validate_shared_repository
from .lesson_requests import LessonRequestStore
from .lesson_retirement import retirement_write
from .state import now


def next_id(prefix: str, reserved) -> str:
    numbers = [int(item[len(prefix):]) for item in reserved if item.startswith(prefix)]
    return f"{prefix}{max(numbers, default=0) + 1}"


def publish_lesson(path: Path, raw: bytes, *, replace: bool = False) -> None:
    """Publish a complete file atomically."""
    path.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        try:
            stream.write(raw)
            stream.flush()
            if replace:
                os.fchmod(stream.fileno(), path.stat().st_mode & 0o777)
            os.fsync(stream.fileno())
            if replace:
                os.replace(stream.name, path)
            else:
                os.link(stream.name, path)
        finally:
            Path(stream.name).unlink(missing_ok=True)


class PendingLessons:
    """Writers hold the project lock. Readers see an atomic snapshot."""

    def __init__(self, control_root: Path):
        self.store = LessonRequestStore(control_root)
        self.path = self.store.folder / "pending.json"

    def read(self) -> dict:
        if self.path.parent.is_symlink():
            raise LessonError(f"{self.path.parent}: expected a regular directory")
        if not self.path.exists() and not self.path.is_symlink():
            return {"entries": {}, "changed_at": None}
        return _json(self.path)

    def project_id(self, root: Path, journal: dict) -> str:
        current = read_project_lessons(root / LESSONS_DIR, optional=True)
        return next_id("L-", {*journal["entries"], *(lesson.id for lesson in current)})

    def add(self, journal: dict, lesson: Lesson, *, draft: str | None = None,
            note: str | None = None, checkout: str | None = None, source: str | None = None) -> None:
        if not re.fullmatch(SHARED_ID if checkout else LOCAL_ID, lesson.id) or lesson.id in journal["entries"]:
            raise LessonError(f"Cannot queue lesson {lesson.id}.")
        entry = {"text": lesson.raw.decode("utf-8"), "draft": draft, "note": note}
        if source is not None:
            entry.update(source=source, decision="approved")
        if checkout:
            entry["checkout"] = checkout
        journal["entries"][lesson.id] = entry
        self.store.write_record(self.path.name, journal)

    def mark_changed(self, journal: dict) -> None:
        journal["changed_at"] = now()
        self.store.write_record(self.path.name, journal)

    def apply(self, root: Path) -> list[str]:
        journal = self.read()
        pending = {key: entry for key, entry in journal["entries"].items() if "text" in entry}
        retirements = {key: entry["retirement"] for key, entry in journal["entries"].items()
                       if "retirement" in entry and not entry["retirement"].get("applied")}
        if retirements or any(not entry.get("checkout") for entry in pending.values()):
            read_project_lessons(root / LESSONS_DIR, optional=True)
        for checkout in sorted({entry["checkout"] for entry in pending.values() if entry.get("checkout")}):
            validate_shared_repository(Path(checkout))
        writes = {}
        for lesson_id, entry in pending.items():
            checkout = entry.get("checkout")
            if not re.fullmatch(SHARED_ID if checkout else LOCAL_ID, lesson_id):
                raise LessonError(f"{self.path}: invalid pending lesson ID {lesson_id}")
            path = (Path(checkout) if checkout else root) / LESSONS_DIR / f"{lesson_id}.md"
            raw = entry["text"].encode()
            if parse_lesson(path, raw).id != lesson_id:
                raise LessonError(f"{path}: lesson ID must match the filename")
            if path.exists() and path.read_bytes() != raw:
                raise LessonError(f"{path}: a different lesson already uses this ID")
            if not path.exists():
                writes[lesson_id] = path
        retirement_writes = {key: retirement_write(root, key, record)
                             for key, record in retirements.items()}
        # Record the change before touching the worktree so a retry can recover.
        if any(retirement_writes.values()) or any(not pending[lesson_id].get("checkout") for lesson_id in writes):
            self.mark_changed(journal)
        for lesson_id, entry in pending.items():
            if lesson_id in writes:
                publish_lesson(writes[lesson_id], entry["text"].encode())
            del entry["text"]
            self.store.write_record(self.path.name, journal)
        for lesson_id, record in retirements.items():
            if write := retirement_writes[lesson_id]:
                path, raw, replace = write
                publish_lesson(path, raw, replace=replace)
            record["applied"] = True
            self.store.write_record(self.path.name, journal)
        return list(dict.fromkeys((*pending, *retirements)))
