"""Read the build's pin and progress without writing to supervisor state."""
from __future__ import annotations

import fcntl
import json
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from buildctl.buildctl import control_root_for
from buildctl.supervisor.audit import AuditIntegrityError
from buildctl.supervisor.phases import merged_metadata
from buildctl.supervisor.safety import ensure_safe_relative
from buildctl.supervisor.state import BuildState, StateStore, SupervisorLocked
from buildctl.supervisor.trust import TrustError, TrustStore, sha256_bytes

from .lessons import discovery_lessons
from .record import RecordError


@contextmanager
def build_view(repo: Path, *, finalize: bool = False) -> Iterator[tuple[BuildState, TrustStore]]:
    store = StateStore(control_root_for(repo))
    trust = TrustStore(repo, store.directory)
    try:
        if finalize:
            with store.lock():
                yield load_progress(store), trust
        else:
            try:
                lock = store.lock_path.open("rb")
            except FileNotFoundError:
                yield load_progress(store), trust
            else:
                with lock:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    yield load_progress(store), trust
    except (BlockingIOError, SupervisorLocked) as exc:
        raise RecordError("Buildctl is busy. Wait for it to stop or pause the build before amending the roadmap.") from exc
    except (AuditIntegrityError, TrustError, OSError) as exc:
        raise RecordError(str(exc)) from exc


def load_progress(store: StateStore) -> BuildState:
    try:
        state = store.load()
    except RuntimeError as exc:
        raise RecordError(str(exc)) from exc
    if state.status not in {"idle", "paused", "complete"} and not (
        state.status == "human_escalation" and state.escalation_code == "CHECKPOINT_REQUIRED"
        and state.pending_approval is not None
    ):
        raise RecordError("The build must be idle, paused, or waiting at a checkpoint to amend the roadmap.")
    return state


def locked_phases(progress: BuildState) -> dict[str, str]:
    locked = {number: "has already run" for number in progress.phase_attempts}
    if progress.current_phase is not None and (progress.active_branch or progress.workspace):
        locked[str(progress.current_phase)] = "has already started"
    locked.update({str(number): "is complete" for number in progress.completed_phases})
    return locked


def snapshot(repo: Path) -> dict:
    with build_view(repo) as (progress, trust):
        anchor = trust.load()
        def pinned_text(path: str) -> str:
            content = (trust.snapshot / path).read_bytes()
            if sha256_bytes(content) != anchor["manifest"].get(path):
                raise RecordError(f"The pinned copy of {path} changed. Start the amendment again.")
            return content.decode()

        roadmap = pinned_text("build.yaml")
        cfg = json.loads(roadmap)
        briefs = {entry["brief"]: pinned_text(entry["brief"]) for entry in cfg.get("specialists", {}).values()}
        prompts = {entry["prompt"]: pinned_text(entry["prompt"]) for entry in cfg["phases"]}
        lessons = discovery_lessons(repo, trust.snapshot, cfg)
        return {"prompts": prompts, "pin": anchor["snapshot_digest"], "commit": anchor["governance_sha"],
                "roadmap": roadmap, "briefs": briefs, "locked": locked_phases(progress),
                "completed": sorted(progress.completed_phases),
                **({"lessons": lessons} if lessons else {})}


def require_current(amendment: dict, progress: BuildState, trust: TrustStore) -> None:
    anchor = trust.load()
    if (anchor["snapshot_digest"], anchor["governance_sha"]) != (amendment["pin"], amendment["commit"]):
        raise RecordError("The pinned roadmap changed. Start a new amendment session.")
    locked = locked_phases(progress)
    for number in locked.keys() | amendment["locked"].keys():
        if amendment["locked"].get(number) != locked.get(number):
            reason = locked.get(number, "changed build status")
            raise RecordError(f"Phase {number} {reason}. Start a new amendment session.")


def read_handoffs(repo: Path, amendment: dict) -> list[dict]:
    cfg = json.loads(amendment["roadmap"])
    completed = set(amendment["completed"])
    result = []
    for phase in cfg["phases"]:
        number = phase["number"]
        if number not in completed:
            continue
        required = merged_metadata(cfg["phase_defaults"], phase)["required_files"]
        paths = [path for path in required if "handoff" in path.lower()]
        if not paths:
            paths = [f"docs/handoffs/PHASE_{number}.md", f"docs/HANDOFF_PHASE_{number}.md"]
        documents = []
        for path in paths:
            try:
                source = ensure_safe_relative(repo, path)
                if source.is_file():
                    documents.append({"path": path, "text": source.read_text(encoding="utf-8")})
            except (OSError, ValueError) as exc:
                raise RecordError(f"Cannot read the handoff for phase {number}: {exc}") from exc
        result.append({"phase": number, "name": phase["name"], "handoffs": documents})
    return result
