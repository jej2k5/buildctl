"""Track whether the operator has pinned the latest applied or synced lessons."""
from pathlib import Path

from .lesson_pending import PendingLessons


def lesson_change_marker(control_root: Path) -> str | None:
    return PendingLessons(control_root).read().get("changed_at")


def require_lesson_pin(control_root: Path, anchor: dict) -> None:
    marker = lesson_change_marker(control_root)
    if marker is not None and marker != anchor.get("lesson_change_marker"):
        raise RuntimeError("Lessons changed, so commit them and pin the new commit with buildctl trust init.")
