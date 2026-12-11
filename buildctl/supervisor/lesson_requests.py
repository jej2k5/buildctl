"""Keep lesson draft requests and operator declines in the control folder."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .lesson_files import LessonError
from .lesson_layout import LESSONS_DIR, _json


class LessonRequestStore:
    """Readers can open either file during a write. Writers hold the project lock."""

    def __init__(self, control_root: Path):
        self.folder = control_root / LESSONS_DIR

    def _read(self, filename: str) -> dict[str, dict]:
        if self.folder.is_symlink():
            raise LessonError(f"{self.folder} must be a regular directory.")
        path = self.folder / filename
        if not path.exists() and not path.is_symlink():
            return {}
        records = _json(path)
        if not isinstance(records, dict) or any(
            not isinstance(record, dict) or not isinstance(record.get("signatures"), list)
            or not all(isinstance(key, str) for key in record["signatures"])
            for record in records.values()
        ):
            raise LessonError(f"{path} must contain records keyed by repeat group.")
        return dict(sorted(records.items()))

    def _write(self, filename: str, records: dict[str, dict]) -> None:
        self.write_record(filename, records)

    def write_record(self, filename: str, records: dict) -> None:
        if self.folder.is_symlink():
            raise LessonError(f"{self.folder}: expected a regular directory")
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.folder, mode="w", encoding="utf-8", delete=False) as stream:
            temporary = Path(stream.name)
            try:
                json.dump(records, stream, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
                stream.close()
                temporary.replace(self.folder / filename)
            finally:
                temporary.unlink(missing_ok=True)

    def read_declines(self, kind: str = "draft") -> dict[str, dict]:
        # Older stores use the bare group key for draft declines.
        prefix = f"{kind}:"
        return {key.removeprefix(prefix): record for key, record in self._read("declined.json").items()
                if key.startswith(prefix) or (kind == "draft" and ":" not in key)}

    def read_requests(self) -> dict[str, dict]:
        declined = _signatures(self.read_declines())
        return {key: record for key, record in self._read("requests.json").items()
                if key not in declined and declined.isdisjoint(record["signatures"])}

    def add_requests(self, groups: dict[str, dict]) -> dict[str, dict]:
        requests = self._read("requests.json")
        known = _signatures(requests) | _signatures(self.read_declines())
        added = {}
        for key, record in sorted(groups.items()):
            if key not in known and known.isdisjoint(record["signatures"]):
                added[key] = record
                known.update([key, *record["signatures"]])
        if added:
            self._write("requests.json", requests | added)
        return added

    def save_request(self, key: str, updates: dict) -> None:
        """Save drafting results without changing the request's repeat signatures."""
        requests = self._read("requests.json")
        if key not in self.read_requests():
            raise LessonError("No pending lesson request matches that group.")
        requests[key] = {**requests[key], **updates, "signatures": requests[key]["signatures"]}
        self._write("requests.json", requests)

    def decline(self, key: str, reason: str) -> None:
        """Record an operator decision. The decline hides any matching requests."""
        declines = self.read_declines()
        if key in declines:
            return
        request = self._read("requests.json").get(key)
        if request is None:
            raise LessonError("No lesson request matches that group.")
        if not reason.strip():
            raise LessonError("Give a reason for declining the lesson request.")
        self.record_decline("draft", key, request["signatures"], reason)

    def record_decline(self, kind: str, key: str, signatures: list[str], reason: str) -> None:
        declines = self._read("declined.json")
        declines[f"{kind}:{key}"] = {"reason": reason, "signatures": signatures}
        self._write("declined.json", declines)


def _signatures(records: dict[str, dict]) -> set[str]:
    return set(records).union(*(record["signatures"] for record in records.values()))
