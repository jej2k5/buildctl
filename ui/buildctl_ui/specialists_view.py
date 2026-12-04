"""Read specialist evidence and present the phase spending approval."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

from buildctl.supervisor import levers
from buildctl.supervisor.budget import PHASE_COST_LIMIT, BudgetLedger, LimitExceeded, _dollars, _total, valid_amount
from buildctl.supervisor.cost_report import _usage_rows
from buildctl.supervisor.evidence import EvidenceBranch, EvidenceError, _check_chain, resolve_branch
from buildctl.supervisor.usage import TOKEN_FIELDS

GRANT_FLAG = "--extra-phase-cost-usd"


def reviewer_name(name: str) -> str:
    return "Generalist" if name == "generalist" else name.removeprefix("specialist:")


def finding_author(finding: dict[str, Any]) -> str:
    names = finding.get("specialists")
    if names:
        return ", ".join(names)
    if name := finding.get("specialist"):
        return name
    return "Combining reviewer" if finding.get("review_source") == "combining" else ""


@lru_cache(maxsize=4)
def _receipts(repo: Path, head: str) -> dict[int, dict[str, Any]]:
    manifests, _ = _check_chain(EvidenceBranch(repo, ref=head))
    return {item["phase"]: item for item in manifests}


def _routing(folder: Path, attempt: int, receipt: dict[str, Any]) -> dict[str, Any]:
    saved = [item for item in receipt.get("artifacts", []) if item["kind"] == "review_routing"]
    if saved and (not attempt or saved[0]["attempt"] == attempt):
        return max(saved, key=lambda item: item["review"])
    candidates = []
    for path in folder.glob(f"REVIEW_ROUTING-{attempt}-*.json"):
        try:
            value = json.loads(path.read_text())
            if isinstance(value.get("routing"), dict):
                candidates.append(value)
        except (OSError, ValueError, AttributeError):
            continue
    return max(candidates, key=lambda item: item["review"], default={})


def call_label(kind: str, names: list[str], briefs: list[str], assignment: str = "") -> str:
    if match := re.fullmatch(r"review-(\d+)-(?:assignment-(\d+)|combine)", kind):
        review, index = match.groups()
        if index is None:
            return f"Combining review {review}"
        index = int(index) - 1
        name = reviewer_name(assignment) if assignment else names[index] if index < len(names) else "Generalist"
        return f"{name} · review {review}"
    if match := re.fullmatch(r"implement-brief-(\d+)", kind):
        index = int(match[1]) - 1
        name = reviewer_name(assignment) if assignment else briefs[index] if index < len(briefs) else ""
        return f"{name} · implementation brief" if name else "Implementation brief"
    return ""


def _reported(usage: dict[str, Any]) -> str:
    if "reported_cost_usd" in usage:
        return "Agent says " + _dollars(Decimal(str(usage["reported_cost_usd"])))
    tokens = [f"{usage[key]:,} {label}" for key, label in TOKEN_FIELDS.items() if key in usage]
    return "Agent says " + ", ".join(tokens) + " tokens" if tokens else "Agent gave no usage"


def _decorate_calls(phase: dict, receipt: dict, usage: dict, flat: dict, names: list[str], briefs: list[str]) -> None:
    calls = {op["id"]: op for op in phase["operations"]}
    records = {record["operation"]: record for attempt in receipt.get("attempts", [])
               for record in attempt["operations"] if record.get("operation")}
    for identity, record in records.items():
        _, separator, suffix = identity.partition(":")
        if identity not in calls and separator:
            status = "unknown" if not record.get("ended_at") else "completed" if record.get("exit_code") == 0 else "failed"
            calls[identity] = {"id": identity, "kind": suffix.partition(":")[0], "status": status,
                               "started_at": record.get("started_at"), "completed_at": record.get("ended_at")}
            phase["operations"].append(calls[identity])
    for identity, call in calls.items():
        record = records.get(identity, {})
        if label := call_label(call["kind"], names, briefs, record.get("assignment", "")):
            call["label"] = label
        row = usage.get(identity, {})
        reserved = row.get("reserved_usd", flat.get(identity, record.get("ledger_usd")))
        reported = row.get("reported_usage", record.get("reported_usage", {}))
        if reserved is not None or reported:
            call["cost"] = {"flat": _dollars(Decimal(str(reserved))) if reserved is not None else "Unavailable",
                            "reported": "Waiting for usage" if not reported and call["status"] == "started"
                            else _reported(reported)}


def add_phase_evidence(model: dict[str, Any], repo: Path, control_root: Path,
                       phase_grants: dict[str, list[float]]) -> None:
    limit = ((model.get("config") or {}).get("limits") or {}).get("max_phase_cost_usd")
    phases = [phase for phase in model["phases"] if phase.get("specialists") or limit is not None]
    if not phases:
        return
    entries = defaultdict(list)
    ledger_ok = True
    try:
        for entry in BudgetLedger(control_root, 0)._entries():
            entries[entry["phase"]].append(entry)
        ledger_exists = (control_root / "costs.jsonl").is_file()
    except (OSError, LimitExceeded):
        ledger_ok = False
        ledger_exists = False
    try:
        usage = {row["operation_id"]: row for row in _usage_rows(control_root)}
    except (OSError, ValueError):
        usage = {}
    receipts = {}
    try:
        if head := resolve_branch(repo).head():
            receipts = _receipts(repo, head)
    except (OSError, ValueError, EvidenceError):
        pass
    roster = {item["name"]: item for item in model["plan"].get("specialists", [])}
    for phase in phases:
        number = phase["number"]
        receipt = receipts.get(number, {})
        picks = list(dict.fromkeys(item["name"] for item in phase.get("specialists", [])))
        briefs = [name for name in picks if not roster.get(name, {}).get("reviewer_only")]
        routing = _routing(control_root / "artifacts" / f"phase-{number}", phase["attempts"], receipt) if picks else {}
        if routing:
            phase["review_routing"] = {
                "review": routing["review"],
                "files": {path: [reviewer_name(name) for name in names] for path, names in routing["routing"].items()},
                "carried": [{"reviewer": reviewer_name(name), "from_review": item["source_review"]}
                            for name, item in routing.get("assignments", {}).items()
                            if item["status"] == "carried_over"],
            }
        flat = {row["operation_id"]: row["cost_usd"] for row in entries[number]
                if row["provider"] != "reported_topup"}
        _decorate_calls(phase, receipt, usage, flat, picks, briefs)
        previous_charges = any("cost" in call for call in phase["operations"])
        spent = _total(entries[number]) if ledger_ok and (ledger_exists or not previous_charges) else None
        cost = phase["spending"] = {"total": _dollars(spent) if spent is not None else "Unavailable"}
        if limit is not None:
            granted = sum((Decimal(str(value)) for value in phase_grants.get(str(number), [])), Decimal(0))
            ceiling = Decimal(str(limit)) + granted
            cost["limit"] = _dollars(ceiling)
            cost["left"] = _dollars(max(Decimal(0), ceiling - spent)) if spent is not None else "Unavailable"
            if granted:
                cost["granted"] = _dollars(granted)


def grant_amount(text: str) -> float | None:
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?|\.[0-9]+", text.strip()):
        return None
    amount = float(text)
    return amount if valid_amount(amount) and amount > 0 else None


def add_cost_grant(model: dict[str, Any], state: Any) -> None:
    stop = model.get("escalation") or {}
    if stop.get("code") != PHASE_COST_LIMIT:
        return
    stop.update(meaning="The phase reached its spending limit.",
                remedy="Review the cost below. You can approve more spending for this phase.")
    if state is None or model["state_error"] or not model["audit"]["ok"]:
        return
    grant = state.extra_attempt_grant
    conditions = [
        levers._condition("lock", "No other buildctl command is running", not model["lock"]["held"]),
        levers._condition("reconciled", "No agent call is left unfinished", not levers.unknown_operations(state)),
        levers._condition("grant", "The grant matches this stop", levers.grant_matches(state)
                          and levers.is_stopped(state) and not state.pending_approval
                          and not grant.consumed and not grant.authorized),
    ]
    model["levers"].append(levers._lever(
        "grant", "Approve more spending", ["retry", "--nonce", grant.nonce if grant else "", GRANT_FLAG], conditions,
        confirm={"kind": "phase_cost", "value": str(state.current_phase), "length": None,
                 "prompt": "Enter the extra dollars to approve"},
        summary="Raise this phase's spending limit. Start runs the phase again.", spends=True,
    ))
