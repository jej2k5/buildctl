"""Copy a passing proposal into the working tree. Never commits, never trusts.

Finalize is the one step that writes into the governed repository, so it is CLI-only and
takes a typed confirmation: a prefix of the proposal digest, the same shape as
`buildctl trust init --confirm`. An agent calling it over MCP would be ceremony as theater.
"""
from __future__ import annotations

import json
from contextlib import nullcontext
from difflib import unified_diff
import subprocess
from pathlib import Path
from typing import Any, Callable

from buildctl.buildctl import control_root_for
from buildctl.supervisor.phases import SPECIALIST_BRIEF_DIRECTORY
from buildctl.supervisor.safety import ensure_safe_relative
from buildctl.supervisor.state import StateStore, SupervisorLocked

from .amendment import build_view, require_current
from .check import check
from .record import Identity, RecordError, Session, State
from .render import read_proposal, render

MIN_CONFIRM = 8


def _buildctl_idle(repo: Path) -> None:
    control = control_root_for(repo)
    if not control.exists():
        return  # buildctl has never run here
    try:
        with StateStore(control).lock():
            pass
    except SupervisorLocked as exc:
        raise RecordError("buildctl holds its lock. Wait for it, or pause the build, then finalize.") from exc
    state = control / "state.json"
    if state.exists():
        try:
            status = json.loads(state.read_text()).get("status")
        except (OSError, json.JSONDecodeError) as exc:
            raise RecordError(f"cannot read buildctl state: {exc}") from exc
        if status == "running":
            raise RecordError("buildctl records a running build. Pause it before changing the roadmap.")


def _proposal_diff(before: dict[str, str], files: dict[str, bytes]) -> str:
    lines = []
    for path, content in files.items():
        lines.extend(unified_diff(before.get(path, "").splitlines(keepends=True),
                                  content.decode().splitlines(keepends=True),
                                  fromfile=f"pinned/{path}" if path in before else "/dev/null", tofile=path))
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                   for line in lines)


def finalize(session: Session, repo: Path, confirm: str, by: Identity, *,
             runner: Callable[..., Any] = subprocess.run) -> dict[str, Any]:
    if by.role != "operator":
        raise RecordError("only the operator finalizes")
    with session.lock():
        state = session.state()
        if state.amendment and Path(state.repo) != repo.resolve():
            raise RecordError("This amendment belongs to another repository.")
        guard = build_view(repo, finalize=True) if state.amendment else nullcontext()
        with guard as current:
            if current:
                require_current(state.amendment, *current)
            return _finalize_locked(session, state, repo, confirm, by, runner)


def _finalize_locked(session: Session, state: State, repo: Path, confirm: str, by: Identity,
                     runner: Callable[..., Any]) -> dict[str, Any]:
    result = check(state, repo, read_proposal(session.proposal_dir))
    if not result["passed"]:
        raise RecordError(f"check fails with {len(result['failures'])} problem(s); run `buildctl-discover check`")
    digest = result["digest"]
    if len(confirm) < MIN_CONFIRM or not digest.startswith(confirm):
        raise RecordError(f"--confirm must be at least the first {MIN_CONFIRM} characters of the proposal digest "
                          "that `buildctl-discover status` shows")
    files = render(state)
    diff = ""
    if state.amendment:
        pinned = state.amendment
        before = {"build.yaml": pinned["roadmap"], **pinned["briefs"], **pinned["prompts"]}
        for path in before:
            target = ensure_safe_relative(repo, path)
            if not target.is_file() or target.read_bytes() != before[path].encode():
                raise RecordError(f"{path} differs from the pinned copy. Start from the pinned version.")
        diff = _proposal_diff(before, files)
        files = {path: content for path, content in files.items() if before.get(path, "").encode() != content}
    else:
        _buildctl_idle(repo)
    if not files:
        raise RecordError("The proposal has no changes to write.")
    dirty = runner(["git", "-C", str(repo), "status", "--porcelain", "--", *files], text=True, capture_output=True)
    if dirty.returncode:
        raise RecordError(f"git status failed: {dirty.stderr.strip()}")
    if dirty.stdout.strip():
        raise RecordError("these paths have uncommitted changes; commit or discard them first:\n" + dirty.stdout.rstrip())
    targets = {}
    for path in files:
        target = ensure_safe_relative(repo, path)
        if (path.startswith(SPECIALIST_BRIEF_DIRECTORY)
                and not target.parent.resolve().is_relative_to(repo.resolve() / SPECIALIST_BRIEF_DIRECTORY)):
            raise RecordError(f"specialist brief must stay under {SPECIALIST_BRIEF_DIRECTORY}")
        if state.amendment:
            if path in pinned["prompts"] or (path not in before and target.exists()):
                raise RecordError(f"{path} already exists. Choose another file before finalizing.")
        targets[path] = target
    # Write the instructions before the roadmap starts pointing to them.
    for path in sorted(files, key=lambda path: path == "build.yaml"):
        target = targets[path]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(files[path])
    prompts = repo / "prompts/phases"
    orphans = sorted(path.relative_to(repo).as_posix() for path in prompts.glob("*.md")
                     if path.relative_to(repo).as_posix() not in files) if prompts.is_dir() else []
    session.record_finalized(digest, sorted(files), by)
    return {"digest": digest, "files": sorted(files), "orphans": [] if state.amendment else orphans,
            **({"diff": diff} if state.amendment else {}),
            "next": ["Review the change: git diff", "Commit it",
                     "Pin it: buildctl trust init --to <commit> --confirm <commit>"]}
