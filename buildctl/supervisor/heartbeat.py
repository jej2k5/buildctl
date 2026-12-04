"""Run-local liveness signal owned by the supervisor."""
from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Lock, Thread
from typing import BinaryIO, Iterator

from .state import now

FILENAME = "heartbeat.json"
INTERVAL_SECONDS = 5


class Heartbeat:
    def __init__(self, control_root: Path, phase: int | None):
        self.path = control_root / FILENAME
        self._step = (phase, "starting", now())
        self._output: tuple[BinaryIO, ...] = ()
        self._last_output_at: str | None = None
        self._lock = Lock()
        self._stop = Event()
        self._thread = Thread(target=self._refresh, name="buildctl-heartbeat", daemon=True)

    def __enter__(self) -> Heartbeat:
        self._write()
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join()
        with suppress(OSError):
            self.path.unlink(missing_ok=True)

    def step(self, phase: int | None, step: str) -> None:
        with self._lock:
            self._step = (phase, step, now())
            self._last_output_at = None
            self._write()

    @contextmanager
    def watch_output(self, *streams: BinaryIO) -> Iterator[None]:
        """Track captured gate output while the command owns the streams."""
        with self._lock:
            self._output = streams
        try:
            yield
        finally:
            with self._lock:
                self._sample_output()
                self._output = ()

    def _sample_output(self) -> None:
        for stream in self._output:
            with suppress(OSError):
                info = os.fstat(stream.fileno())
                if info.st_size:
                    stamp = datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat()
                    if self._last_output_at is None or stamp > self._last_output_at:
                        self._last_output_at = stamp

    def _refresh(self) -> None:
        while not self._stop.wait(INTERVAL_SECONDS):
            with self._lock:
                self._write()

    def _write(self) -> None:
        phase, step, started_at = self._step
        self._sample_output()
        # A failed write leaves the previous heartbeat to age out.
        with suppress(OSError):
            fd, temporary = tempfile.mkstemp(prefix="heartbeat-", suffix=".tmp", dir=self.path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump({"at": now(), "pid": os.getpid(), "phase": phase,
                               "step": step, "step_started_at": started_at,
                               "gate_output_at": self._last_output_at}, stream)
                os.replace(temporary, self.path)
            finally:
                Path(temporary).unlink(missing_ok=True)
