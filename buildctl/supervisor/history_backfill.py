"""Recover phase history from this machine's saved build state."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from contextlib import ExitStack
from pathlib import Path

from .debate import side_for_turn
from .history_read import history_date, read_project_history
from .inspect import explain
from .lesson_calls import lesson_calls
from .project_history import (HistoryRef, capture_debate, capture_findings,
                              machine_identity, make_entry, mark_fix_round)
from .state import StateStore, SupervisorLocked


def state_copies(control_root: Path) -> list[Path]:
    if not control_root.parent.is_dir() or os.environ.get("BUILDCTL_STATE_DIR"):
        return []
    return sorted(path for path in control_root.parent.iterdir()
                  if path.name != control_root.name and path.name.startswith(control_root.name)
                  and not path.is_symlink() and (path / "state.json").is_file())


def recorded_output(store: StateStore, phase: int, operation) -> dict:
    """Only read the recorded artifact with matching bytes, also in moved state copies."""
    if operation.status != "completed" or not operation.output_path or not operation.output_digest:
        return {}
    folder = store.directory / "artifacts" / f"phase-{phase}"
    path = folder / Path(operation.output_path).name
    if not path.resolve().is_relative_to(store.directory):
        return {}
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != operation.output_digest:
            return {}
        value = json.loads(raw)
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def recover_data(store: StateStore, state, phase: int, attempt: int, started_at: str | None) -> dict:
    same_attempt = started_at and started_at == state.phase_history.get("started_at")
    if state.phase_history and (state.current_phase == phase or same_attempt):
        return {"started_at": started_at, **state.phase_history}
    data = {"started_at": started_at}
    proposals: dict[int, dict | None] = {}
    operations = sorted(state.operations.items(), key=lambda pair: pair[1].started_at or "")
    for key, operation in operations:
        parts = key.split(":")
        if operation.phase != phase or len(parts) != 3 or parts[2] != str(attempt):
            continue
        kind = parts[1]
        doc_pass = re.fullmatch(r"document-\d+-(\d+)", kind)
        if kind.startswith(("remediate-", "adr-")) or (doc_pass and int(doc_pass[1]) > 0):
            mark_fix_round(data)
        output = recorded_output(store, phase, operation)
        if kind.startswith(("implement", "remediate-", "adr-")) and "summary" in output:
            data["summary"] = output["summary"]
        if kind.startswith("review-") and "verdict" in output and isinstance(output.get("findings"), list):
            report = {**output, "findings": [item for item in output["findings"]
                                             if isinstance(item, dict) and "status" in item]}
            capture_findings(data, report, after_fix_round=False)
        turn = re.fullmatch(r"debate-(\d+)-turn-(\d+)", kind)
        if turn and "argument" in output:
            number, index = map(int, turn.groups())
            capture_debate(data, number, **{side_for_turn(index): output["argument"]})
            if output.get("accept") is not None:
                proposal = proposals.get(number)
                if isinstance(proposal, dict):
                    capture_debate(data, number, result=proposal.get("decision"))
            proposals[number] = output.get("proposal")
    return data


def recover_phases(store: StateStore, state):
    starts = {}
    ends = {}
    events = list(state.history)
    if store.audit.path.exists():
        for line in store.audit.path.read_text().splitlines():
            event = json.loads(line)
            events.append({**event["payload"], "event": event["event_type"], "at": event["timestamp"]})
    for event in sorted(events, key=lambda item: item.get("at") or ""):
        phase = event.get("phase")
        if event["event"] == "phase_started":
            starts[phase, event.get("attempt")] = event.get("at")
        elif event["event"] == "phase_completed":
            ends[phase] = event.get("at")
    phases = dict.fromkeys(state.completed_phases)
    failure = state.last_failure or {}
    if failure.get("phase") is not None and failure.get("code"):
        phases.setdefault(failure["phase"], failure["code"])
    if (state.current_phase is not None and state.status in {"failed", "human_escalation"}
            and state.escalation_code and state.escalation_code != "CHECKPOINT_REQUIRED"
            and not state.pending_approval and not state.pending_debate
            and state.phase_step != "committed"):
        phases.setdefault(state.current_phase, state.escalation_code)
    for phase, code in phases.items():
        attempt = state.phase_attempts.get(str(phase), 1)
        started_at = starts.get((phase, attempt))
        ended_at = ends.get(phase) or state.updated_at
        yield phase, attempt, ended_at, recover_data(store, state, phase, attempt, started_at), explain(code)


def backfill(git, control_root: Path, config: dict) -> int:
    with ExitStack() as locks:
        store = StateStore(control_root)
        try:
            state = locks.enter_context(store.lock_when_stopped())
        except SupervisorLocked as exc:
            raise RuntimeError("The supervisor holds the project lock. Try backfill again when it is free.") from exc
        sources = [(store, state)]
        for directory in state_copies(control_root):
            copy = StateStore(directory)
            try:
                sources.append((copy, copy.load()))
            except (RuntimeError, AttributeError):
                print(f"Could not read saved build state in {directory.name!r}. Skipping this copy.",
                      file=sys.stderr)

        project, credentials, entries = read_project_history(git)
        covered = {entry["phase"] for entry in entries}
        recovered = {}
        for store, state in sources:
            for phase, attempt, ended, data, stop in recover_phases(store, state):
                if phase not in covered:
                    prior = recovered.get(phase)
                    if prior is None or history_date(ended) > history_date(prior[1]):
                        recovered[phase] = attempt, ended, data, stop, store.directory
        if not recovered:
            return 0

        credentials.extend(os.environ[name] for role in config.get("roles", {}).values()
                           for name in role.get("credential_env", []) if os.environ.get(name))
        state_home = control_root if os.environ.get("BUILDCTL_STATE_DIR") else control_root.parent
        machine = machine_identity(state_home)
        ref = HistoryRef(git.root, git.runner, machine)
        label = os.environ.get("BUILDCTL_MACHINE_LABEL")
        written = 0
        for phase, (attempt, ended, data, stop, directory) in sorted(recovered.items()):
            entry = make_entry(project, machine, label, phase, attempt, data, stop, credentials,
                               ended_at=ended, calls=lesson_calls(directory, phase, attempt))
            written += ref.append(entry, control_root / "tmp")
        return written
