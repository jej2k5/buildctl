"""The read model every front end renders: one JSON document, computed only from kernel state.

Nothing here mutates anything, takes the state lock or calls an agent. It degrades instead of
failing: an untrusted repository, a stale sandbox record or a corrupt audit chain is reported as
a fact the operator can act on, because those are exactly the moments a front end is needed.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .requests import contract as request_contract
from . import levers as lever_rules
from .audit import AuditChain
from .budget import BudgetLedger, LimitExceeded
from .debate import side_for_turn
from .evidence import _printable, last_output_at, receipts_state, recording_enabled
from .heartbeat import FILENAME as HEARTBEAT_FILENAME
from .isolation import IsolationError, production_backend, require_fresh_conformance
from .kernel import kernel_identity
from .operations import SPECIALIST_COST_KEYS
from .phases import ConfigurationError, load_config, merged_metadata
from .phaseview import documentation_summary, phase_steps
from .review import NON_BLOCKING_FINDING_STATUSES
from .state import BuildState, StateStore
from .trust import TrustError, TrustStore

# What each stop means and what to do, in plain words. Internal names (reconcile, generation,
# governance) stay in code and the reference manual; the operator reads these sentences.
ESCALATIONS: dict[str, tuple[str, str]] = {
    "CHECKPOINT_REQUIRED": ("A checkpoint needs your OK before the build goes on.",
                            "Look at what it asks you to check, then approve it."),
    "PHASE_BLOCKED": ("The implementer stopped: something the phase needs is missing. Nothing was "
                      "reviewed or committed.",
                      "Add what's missing, or change the phase prompt and pin the new commit with `buildctl trust init`, then retry."),
    "PHASE_FAILED": ("The implementer gave up on this try. Nothing was reviewed or committed.",
                     "Read what the implementer said, then retry."),
    "REVIEW_BLOCKED": ("The reviewer won't pass this phase yet.",
                       "Read the findings. Change the phase prompt, or decide yourself, then retry."),
    "GENERATED_FILE_MISMATCH": ("A declared generated file failed its rebuild check.",
                                "Read the gate result, fix the generator or its inputs, then retry."),
    "GATE_ENVIRONMENT_FAILURE": ("Setup couldn't run a tool or the sandbox couldn't start a check. No fix round ran.",
                                 "Read the stop detail, fix the machine (often a tool installed inside the home "
                                 "folder), run `buildctl isolation verify`, then retry."),
    lever_rules.REMEDIATION_NO_PROGRESS: (
        "The last fix round left the same failures.",
        "Fix the cause, then run `buildctl retry --authorize-extra-attempt --nonce <n>` with the nonce from status."),
    "REVIEW_COVERAGE_GAP": ("Some changed files have no review assignment.",
                            "Check the paths in the stop detail and the review routing artifact."),
    "UNREVIEWABLE_DELTA": ("The change has binary or very large files the reviewer can't read.",
                           "Change the phase so it only writes files a reviewer can read, then retry."),
    "DEBATE_REQUIRES_HUMAN": ("The review sent findings to a debate, and it waits for your ruling.",
                              "Decide it in the console or with `buildctl debate decide`, then start. "
                              "The same try picks up; nothing is rebuilt."),
    "DEBATE_UNRESOLVED": ("The debate ended without agreement.",
                          "Decide the question, change the phase prompt, then retry."),
    "DEBATE_AWAITING_DECISION": ("The agents argued over the findings and didn't agree. You decide.",
                                 "Read the debate, then pick one: the finding stands, the code stands, or your own "
                                 "ruling. Decide in the console or with `buildctl debate decide`."),
    "UNKNOWN_EXTERNAL_OPERATION": ("An agent call stopped and buildctl can't tell if it finished.",
                                   "Look at what it left. Keep its output, or run the call again."),
    "OPERATION_TIMEOUT_UNKNOWN": ("An agent call ran out of time, and buildctl can't tell if it finished.",
                                  "Look at what it left. Keep its output, or run the call again."),
    "STALE_RUN_UNKNOWN_OPERATION": ("The last run died while agents were working.",
                                    "For each unfinished agent call, keep its output or run it again. Then retry."),
    "STALE_RUN": ("The last run died between agent calls.", "Retry."),
    "AUTHENTICATION_REQUIRED": ("An agent CLI is logged out.", "Log in, then retry."),
    "DAILY_BUDGET_UNAVAILABLE": ("The next agent call would go over today's spending limit.",
                                 "Wait until midnight UTC, or raise the limit and pin the new commit. Then retry."),
    "ADVANCE_PRECONDITIONS_UNMET": ("The phase passed review, but the spending record or a required "
                                    "approval no longer adds up.", "Fix what the detail names, then retry."),
    "AGENT_OPERATION_FAILED": ("An agent call failed.", "Fix the cause in the detail, then retry."),
    "PHASE_DEADLINE_EXCEEDED": ("The phase ran past its time limit.", "Retry. The new try gets a fresh time limit."),
    "DELTA_CHANGED_AFTER_REVIEW": ("What would be committed isn't what the reviewer saw.",
                                   "Find out why before retrying. This should never happen."),
    "STALE_DEBATE_RESULT": ("The debate result was written for a different phase or starting commit.",
                            "Run the debate again for the current request, then retry."),
    "DOC_SCOPE_VIOLATION": ("The docs writer changed files outside the docs folders. Nothing was "
                            "reviewed or committed.",
                            "The detail lists the files. Retry, or if they should count as docs, add them to "
                            "documentation.paths and pin the new commit."),
    "AGENT_RECORD_INCOMPLETE": ("Part of the phase wasn't recorded, so buildctl won't commit it.",
                                "Fix the cause in the detail, such as a full disk, then retry. A retry starts over."),
    "UNEXPECTED_FAILURE": ("buildctl hit an error it doesn't recognize.",
                           "Read the detail, fix the cause, then retry."),
}
CEILING = ("This phase hit a limit: too many retries, fix rounds or reviews, or too many failures in a row.",
           "Allow one extra try, or fix the cause first.")


def checkpoint_meaning(checkpoint: str) -> str:
    if checkpoint == "mvp_completion":
        return "The MVP milestone is done. It needs your OK before the build goes on."
    if checkpoint.startswith("merge-phase-"):
        return f"Phase {checkpoint.removeprefix('merge-phase-')} passed review and is committed. It's set to merge only with your OK."
    if checkpoint.startswith("phase-"):
        return f"Phase {checkpoint.removeprefix('phase-')} has a checkpoint. It needs your OK before it starts."
    return ESCALATIONS["CHECKPOINT_REQUIRED"][0]


def explain(code: str | None, checkpoint: str | None = None) -> dict[str, str] | None:
    if not code:
        return None
    aspect = "caution" if code in lever_rules.WAITING_CODES else "danger"
    if code == "CHECKPOINT_REQUIRED" and checkpoint:
        return {"code": code, "aspect": aspect, "meaning": checkpoint_meaning(checkpoint),
                "remedy": ESCALATIONS[code][1]}
    meaning, remedy = CEILING if code.endswith("_EXHAUSTED") else ESCALATIONS.get(
        code, ("buildctl stopped.", "Read the detail."))
    return {"code": code, "aspect": aspect, "meaning": meaning, "remedy": remedy}


def _git(repo: Path, *args: str, runner: Callable[..., Any] = subprocess.run) -> str | None:
    result = runner(["git", "-C", str(repo), *args], text=True, capture_output=True)
    return result.stdout.strip() if result.returncode == 0 else None


def _age_hours(stamp: str | None) -> float | None:
    if not stamp:
        return None
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).total_seconds() / 3600
    except ValueError:
        return None


def _lock(control_root: Path, status: str) -> dict[str, Any]:
    """Who last took the lock, and whether that process is alive.

    Probing with flock would briefly take the lock and make a concurrent command fail, so the
    holder is inferred: the lock file names the last taker, and a live `running` process
    holds it for the length of the run.
    """
    path = control_root / "supervisor.lock"
    try:
        value = json.loads(path.read_text() or "{}")
    except (OSError, ValueError):
        value = {}
    pid = value.get("pid")
    alive = False
    if isinstance(pid, int) and pid != os.getpid():
        try:
            os.kill(pid, 0)
            alive = True
        except PermissionError:
            alive = True
        except OSError:
            alive = False
    return {"pid": pid, "host": value.get("host"), "at": value.get("at"), "alive": alive,
            "held": alive and status == "running"}


def _heartbeat_time(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("expected a timestamp")
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("expected a timestamp with a time zone")
    return stamp


def _process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return True


def read_heartbeat(control_root: Path, *, now: datetime | None = None,
                   recording: bool = False) -> dict[str, Any]:
    """Read the supervisor signal without acquiring the state lock."""
    try:
        data = json.loads((control_root / HEARTBEAT_FILENAME).read_text())
        if not isinstance(data, dict):
            raise ValueError("expected a heartbeat object")
        at = _heartbeat_time(data["at"])
        started_at = _heartbeat_time(data["step_started_at"])
        pid, phase, step = data["pid"], data["phase"], data["step"]
        if (type(pid) is not int or pid <= 0 or (phase is not None and type(phase) is not int)
                or not isinstance(step, str) or not step or started_at > at):
            raise ValueError("invalid heartbeat fields")
    except FileNotFoundError:
        return {"status": "absent"}
    except (OSError, ValueError, KeyError):
        return {"status": "stopped_responding"}

    now = now if now is not None else datetime.now(timezone.utc)
    result = {"at": data["at"], "pid": pid, "phase": phase, "step": step,
              "step_started_at": data["step_started_at"]}
    if not 0 <= (now - at).total_seconds() < 15 or not _process_alive(pid):
        return {**result, "status": "stopped_responding"}

    activity_at = started_at
    activity = [data.get("gate_output_at")]
    if recording and phase is not None:
        activity.append(last_output_at(control_root, phase))
    for value in activity:
        try:
            output_at = _heartbeat_time(value)
        except ValueError:
            continue
        if activity_at <= output_at <= now:
            activity_at = output_at
    status = "quiet" if (now - activity_at).total_seconds() > 300 else "working"
    return {**result, "status": status, "last_activity_at": activity_at.isoformat()}


def audit_events(control_root: Path, after: int = 0, limit: int = 500,
                 request: str | None = None) -> list[dict[str, Any]]:
    path = control_root / "audit.jsonl"
    if not path.exists():
        return []
    result = []
    for line in path.read_text().splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            break
        if request is not None and entry.get("payload", {}).get("request_id") != request:
            continue
        if entry.get("sequence", 0) > after:
            result.append(entry)
            if len(result) >= limit:
                break
    return result


def _artifacts(control_root: Path, number: int) -> list[dict[str, Any]]:
    directory = control_root / "artifacts" / f"phase-{number}"
    if not directory.is_dir():
        return []
    return [{"name": item.name, "path": str(item), "bytes": item.stat().st_size}
            for item in sorted(directory.iterdir()) if item.is_file()]


def _debate(control_root: Path, number: int, state: BuildState) -> dict[str, Any] | None:
    """The latest debate buildctl ran in this phase: the turns so far, and what waits on the operator."""
    directory = control_root / "artifacts" / f"phase-{number}"
    turns: dict[int, list[tuple[int, Path]]] = {}
    for path in directory.glob("DEBATE_TURN-*-*.json"):
        parts = path.stem.split("-")
        if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
            turns.setdefault(int(parts[1]), []).append((int(parts[2]), path))
    pending = state.pending_debate
    if not turns:
        if pending and pending.interactive and pending.phase == number:
            return _interactive_debate(directory, pending)
        return None
    debate = max(turns)
    entries = []
    for turn, path in sorted(turns[debate]):
        try:
            value = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        # Agent text, shown in a console that holds levers: printable characters only.
        entries.append({"turn": turn, "side": side_for_turn(turn),
                        "argument": _printable(value.get("argument"), 20_000),
                        "proposal": value.get("proposal"), "accepted": value.get("accept") is not None})
    waiting = bool(pending and pending.phase == number and pending.debate == debate)
    findings = [{"id": item.get("id"), "path": item.get("path"), "severity": item.get("severity"),
                 "claim": _printable(item.get("claim"), 2000),
                 "required_change": _printable(item.get("required_change"), 2000)}
                for item in state.findings.values()
                if waiting and item.get("id") in pending.finding_ids]
    return {"number": debate, "turns": entries, "findings": findings,
            "awaiting_decision": waiting and pending.answer is None,
            "answer": pending.answer if waiting else None}


def _interactive_debate(directory: Path, pending: Any) -> dict[str, Any]:
    """An interactive arbiter's request: no turns, the findings it names, waiting on the operator."""
    try:
        request = json.loads((directory / "DEBATE_REQUEST.json").read_text())
    except (OSError, ValueError):
        request = {}
    findings = [{"id": item.get("id"), "path": item.get("path"), "severity": item.get("severity"),
                 "claim": _printable(item.get("claim"), 2000),
                 "rationale": _printable(item.get("rationale"), 2000),
                 "required_change": _printable(item.get("required_change"), 2000)}
                for item in request.get("findings", []) if isinstance(item, dict)]
    return {"number": pending.debate, "turns": [], "findings": findings, "interactive": True,
            "awaiting_decision": pending.answer is None, "answer": pending.answer}


def _latest_review(control_root: Path, number: int) -> dict[str, Any] | None:
    directory = control_root / "artifacts" / f"phase-{number}"
    reviews = sorted(directory.glob("REVIEW_RESULT-*.json"),
                     key=lambda item: int(item.stem.rsplit("-", 1)[-1]) if item.stem.rsplit("-", 1)[-1].isdigit() else 0)
    for review in reversed(reviews):
        try:
            value = json.loads(review.read_text())
        except (OSError, ValueError):
            continue
        return {"file": review.name, "verdict": value.get("verdict"), "attempt": value.get("attempt"),
                "findings": value.get("findings", []), "coverage": value.get("coverage", [])}
    return None


def _evidence_flags(control_root: Path, number: int) -> list[dict[str, Any]]:
    try:
        return json.loads((control_root / "artifacts" / f"phase-{number}" / "EVIDENCE_FLAGS.json").read_text())["flags"]
    except (OSError, ValueError, KeyError):
        return []


def _gates(control_root: Path, number: int) -> list[dict[str, Any]]:
    directory = control_root / "artifacts" / f"phase-{number}"
    result = []
    for gate in sorted(directory.glob("GATE_RESULT-*.json")):
        try:
            value = json.loads(gate.read_text())
        except (OSError, ValueError):
            continue
        result.append({"file": gate.name, "passed": value.get("passed"), "details": value.get("details")})
    return result


def inspect(repo: Path, control_root: Path, runner: Callable[..., Any] = subprocess.run) -> dict[str, Any]:
    repo, control_root = repo.resolve(), control_root.resolve()
    store = StateStore(control_root)
    trust_store = TrustStore(repo, control_root, runner)

    trust: dict[str, Any] = {"initialized": trust_store.anchor_path.is_file(), "ok": False, "error": None}
    config: dict[str, Any] | None = None
    config_source = None
    snapshot_digest = None
    try:
        anchor = trust_store.load()
        trust.update(ok=True, governance_sha=anchor["governance_sha"], snapshot_digest=anchor["snapshot_digest"],
                     governed_files=sorted(anchor["manifest"]), executables=anchor.get("executables", {}),
                     kernel=anchor.get("kernel"))
        snapshot_digest = anchor["snapshot_digest"]
        config, config_source = trust_store.config(), "trusted snapshot"
    except (TrustError, ConfigurationError, KeyError, ValueError) as exc:
        trust["error"] = str(exc)
    trust["running_kernel"] = kernel_identity()
    config_error = None
    if config is None:
        try:
            config, config_source = load_config(repo / "build.yaml"), "working tree (untrusted)"
        except ConfigurationError as exc:
            config_error = str(exc)

    isolation: dict[str, Any] = {"fresh": False, "verified_at": None, "age_hours": None, "error": None}
    record_path = control_root / "isolation-conformance.json"
    try:
        isolation["verified_at"] = json.loads(record_path.read_text()).get("verified_at")
        isolation["age_hours"] = _age_hours(isolation["verified_at"])
    except (OSError, ValueError):
        pass
    try:
        if snapshot_digest is None:
            raise IsolationError("trust is not initialized, so the sandbox record cannot be checked")
        require_fresh_conformance(control_root, production_backend(), snapshot_digest)
        isolation["fresh"] = True
    except IsolationError as exc:
        isolation["error"] = str(exc)

    audit = {"ok": True, "sequence": 0, "head": "0" * 64, "error": None}
    try:
        audit["sequence"], audit["head"] = AuditChain(control_root).verify()
    except RuntimeError as exc:
        audit.update(ok=False, error=str(exc))

    state_error = None
    bootstrapped = store.path.exists()
    try:
        state = store.load()
    except RuntimeError as exc:
        state, state_error = BuildState(), str(exc)

    limit = float(config["limits"]["max_daily_cost_usd"]) if config else 0.0
    ledger = BudgetLedger(control_root, limit)
    budget: dict[str, Any] = {"limit": limit, "spent_today": 0.0, "ok": True, "error": None, "by_phase": {}}
    try:
        entries = ledger._entries()
        budget["spent_today"] = ledger.spent_today()
        for item in entries:
            key = str(item["phase"])
            budget["by_phase"][key] = round(budget["by_phase"].get(key, 0.0) + float(item["cost_usd"]), 2)
        budget["spent_total"] = round(sum(float(item["cost_usd"]) for item in entries), 2)
    except LimitExceeded as exc:
        budget.update(ok=False, error=str(exc))
    costs = (config or {}).get("operation_cost_usd", {})
    cheapest = min((float(value) for key, value in costs.items() if key not in SPECIALIST_COST_KEYS), default=0.0)
    budget_ok = budget["ok"] and budget["spent_today"] + cheapest <= limit

    lock = _lock(control_root, state.status)
    head_sha = _git(repo, "rev-parse", "HEAD", runner=runner)
    tree_hash = _git(repo, "rev-parse", "HEAD^{tree}", runner=runner)

    phases: list[dict[str, Any]] = []
    if config:
        before = set(config["checkpoints"].get("before_phases", []))
        stations = {}
        for name, number in config.get("milestones", {}).items():
            stations.setdefault(int(number), []).append(name)
        for item in config["phases"]:
            number = item["number"]
            key = str(number)
            meta = merged_metadata(config["phase_defaults"], item)
            if number in state.completed_phases:
                aspect = "clear"
            elif number == state.current_phase:
                waiting = state.pending_approval or lever_rules.is_waiting(state)
                aspect = ("caution" if waiting else "danger" if lever_rules.is_stopped(state)
                          else "occupied")
            else:
                aspect = "pending"
            operations = [asdict(op) for op in state.operations.values() if op.phase == number]
            if any(op["status"] == "unknown" for op in operations):
                aspect = "unknown"
            track = phase_steps(state, number, operations, config, lock["held"], control_root)
            phases.append({
                "number": number, "name": item["name"], "aspect": aspect,
                **({"specialists": item.get("specialists", [])} if config.get("specialists") else {}),
                "merge_policy": meta["merge_policy"], "checkpoint": number in before,
                "milestones": stations.get(number, []),
                "attempts": state.phase_attempts.get(key, 0),
                "remediations": state.remediation_attempts.get(key, 0),
                "reviews": state.semantic_review_attempts.get(key, 0),
                "debates": state.debate_attempts.get(key, 0),
                # Documenter passes in any attempt; None when documentation is off for the phase.
                "doc_passes": (sum(1 for op in operations if ":document-" in op["id"]
                                   and op["id"].endswith(f":{track['attempt']}"))
                               if track["documentation"] not in (None, "off") else None),
                "documentation": track["documentation"], "track": track,
                "cost_usd": budget["by_phase"].get(key, 0.0),
                "operations": operations,
            })
    remaining = [p["number"] for p in phases if p["number"] not in state.completed_phases]

    current = None
    if state.current_phase is not None:
        number = state.current_phase
        debate_request = control_root / "artifacts" / f"phase-{number}" / "DEBATE_REQUEST.json"
        current = {"number": number, "step": state.phase_step, "deadline_at": state.deadline_at,
                   "branch": state.active_branch, "base_sha": state.base_sha,
                   "review": _latest_review(control_root, number), "gates": _gates(control_root, number),
                   "artifacts": _artifacts(control_root, number), "evidence_flags": _evidence_flags(control_root, number),
                   "debate_request": str(debate_request) if debate_request.is_file() else None,
                   "debate": _debate(control_root, number, state)}

    outputs = {}
    for key, op in state.operations.items():
        if op.status == "unknown":
            outputs[key] = any(path and Path(path).is_file() for path in (op.output_path, op.untrusted_output_path))

    findings = [dict(value, key=key) for key, value in state.findings.items()]
    open_findings = [item for item in findings if item.get("status", "open") not in NON_BLOCKING_FINDING_STATUSES]

    facts = {"trust_ok": trust["ok"], "trust_detail": trust["error"] or "",
             "isolation_fresh": isolation["fresh"], "isolation_detail": isolation["error"] or "",
             "bootstrapped": bootstrapped, "lock_held": lock["held"],
             "lock_detail": f"pid {lock['pid']} is running" if lock["held"] else "",
             "budget_ok": budget_ok, "budget_detail": f"${budget['spent_today']:.2f} of ${limit:.2f} spent today",
             "remaining_phases": remaining, "tree_hash": tree_hash, "head_sha": head_sha,
             "operation_outputs": outputs}

    return {
        "schema": 1,
        "identity_contract": request_contract(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repo": {"path": str(repo), "branch": _git(repo, "rev-parse", "--abbrev-ref", "HEAD", runner=runner),
                 "head_sha": head_sha, "tree_hash": tree_hash,
                 "integration_branch": (config or {}).get("git", {}).get("integration_branch", "main")},
        "control_root": str(control_root),
        "config": {"source": config_source, "error": config_error,
                   "limits": (config or {}).get("limits"), "milestones": (config or {}).get("milestones"),
                   "checkpoints": (config or {}).get("checkpoints")},
        "evidence": {"recording": recording_enabled(config or {}),
                     "push": bool((config or {}).get("git", {}).get("push")), **receipts_state(repo, runner, (config or {}).get("git", {}).get("remote", "origin"))},
        "trust": trust, "isolation": isolation, "audit": audit, "budget": budget, "lock": lock,
        "heartbeat": read_heartbeat(control_root, recording=recording_enabled(config or {})),
        "bootstrapped": bootstrapped, "state_error": state_error,
        "state": {"status": state.status, "generation": state.generation, "current_phase": state.current_phase,
                  "phase_step": state.phase_step, "completed_phases": state.completed_phases,
                  "consecutive_failures": state.consecutive_failures, "started_at": state.started_at,
                  "updated_at": state.updated_at,
                  "pending_approval": asdict(state.pending_approval) if state.pending_approval else None,
                  "extra_attempt_grant": asdict(state.extra_attempt_grant) if state.extra_attempt_grant else None,
                  "pending_debate": ({key: value for key, value in asdict(state.pending_debate).items()
                                      if key != "nonce"} if state.pending_debate else None)},
        "escalation": dict(explain(state.escalation_code,
                                   state.pending_approval.checkpoint if state.pending_approval else None),
                           detail=state.escalation_detail)
        if state.escalation_code else None,
        "current": current,
        "phases": phases,
        "findings": {"open": open_findings, "total": len(findings)},
        "documentation": documentation_summary(config),
        "levers": lever_rules.levers(state, facts) if not state_error and audit["ok"] else [],
    }
