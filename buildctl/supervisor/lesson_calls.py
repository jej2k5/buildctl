"""Keep lesson IDs available for history even when receipts are disabled."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path


def _directory(root: Path, phase: int, attempt: int) -> Path:
    return root / "lesson-calls" / str(phase) / str(attempt)


def record_lesson_call(root: Path, phase: int, attempt: int, operation: str, role: str,
                       lesson_ids: tuple[str, ...]) -> None:
    # Each parallel call writes a separate file. Readers see only complete records.
    directory = _directory(root, phase, attempt)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, suffix=".tmp", delete=False) as stream:
        path = Path(stream.name)
        try:
            json.dump({"operation": operation, "role": role, "lesson_ids": list(lesson_ids)}, stream)
            stream.close()
            path.rename(path.with_suffix(".json"))
        finally:
            path.unlink(missing_ok=True)


def lesson_calls(root: Path, phase: int, attempt: int) -> list[dict]:
    calls = [json.loads(path.read_text()) for path in _directory(root, phase, attempt).glob("*.json")]
    return sorted(calls, key=lambda call: (call["operation"], call["lesson_ids"]))
