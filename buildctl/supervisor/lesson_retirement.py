"""Prepare operator retirements for the pending lesson journal."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .lesson_files import LESSON_ID, LessonError
from .lesson_layout import LESSONS_DIR, RETIRED_DIR, RETIREMENT_SUFFIX, read_project_lessons
from .safety import redact


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _retired_bytes(raw: bytes) -> bytes:
    # Preserve the rest of the file, including its line endings.
    boundaries = re.compile(rb"^---\r?$", re.MULTILINE)
    closing = boundaries.search(raw, boundaries.match(raw).end()).start()
    front = re.sub(rb"^status: [^\r\n]+", b"status: retired", raw[:closing], flags=re.MULTILINE)
    return front + raw[closing:]


def queue_retirement(root: Path, pending, lesson_id: str, reason: str) -> None:
    journal = pending.read()
    entry = journal["entries"].setdefault(lesson_id, {"draft": None})
    if "retirement" in entry:
        raise LessonError(f"{lesson_id} already has a retirement recorded.")
    lesson = next((item for item in read_project_lessons(root / LESSONS_DIR, optional=True)
                   if item.id == lesson_id and item.status == "active"), None)
    if lesson is None:
        raise LessonError(f"No active lesson has ID {lesson_id}.")
    if "text" in entry:
        raise LessonError(f"Apply the pending addition for {lesson_id} first.")
    reason = redact(reason, limit=len(reason)).strip()
    if not reason:
        raise LessonError("Give a reason for retiring the lesson.")
    retirement = {"reason": reason}
    if lesson_id.startswith("L-"):
        retirement.update(before=_digest(lesson.raw), after=_digest(_retired_bytes(lesson.raw)))
    entry["retirement"] = retirement
    pending.store.write_record(pending.path.name, journal)


def retirement_write(root: Path, lesson_id: str, retirement: dict) -> tuple[Path, bytes, bool] | None:
    if not LESSON_ID.fullmatch(lesson_id):
        raise LessonError(f"Invalid pending retirement ID {lesson_id}.")
    folder = root / LESSONS_DIR
    if lesson_id.startswith("S-"):
        path = folder / RETIRED_DIR / f"{lesson_id}{RETIREMENT_SUFFIX}"
        raw = (json.dumps({"id": lesson_id, "reason": retirement["reason"]}) + "\n").encode()
        if path.exists():
            if path.read_bytes() == raw:
                return None
            raise LessonError(f"{path}: a different retirement already exists")
        return path, raw, False

    path = folder / f"{lesson_id}.md"
    if not path.is_file():
        raise LessonError(f"{path}: the lesson disappeared before apply")
    raw = path.read_bytes()
    digest = _digest(raw)
    if digest == retirement["after"]:
        return None
    if digest != retirement["before"]:
        raise LessonError(f"{path}: the lesson changed after its retirement was queued")
    return path, _retired_bytes(raw), True
