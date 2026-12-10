"""Read the usage log and summarize the available build history."""
from __future__ import annotations

import json
from collections import defaultdict, deque
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from .budget import BudgetLedger
from .evidence import phase_records, usage_of
from .usage import TOKEN_FIELDS, reported_usage


def _usage_rows(control_root: Path) -> list[dict[str, Any]]:
    path = control_root / "usage.jsonl"
    try:
        with path.open(encoding="utf-8") as stream:
            return [json.loads(line) for line in stream if line.endswith("\n")]
    except FileNotFoundError:
        return []


def _draft_charges(control_root: Path) -> list[dict[str, Any]] | None:
    path = control_root / "drafts" / "costs.jsonl"
    try:
        lines = path.read_text(errors="replace").splitlines()
    except FileNotFoundError:
        return []
    except OSError:
        return None
    charges = []
    for line in lines:
        try:
            charge = json.loads(line)
        except ValueError:
            continue
        if isinstance(charge, dict):
            charges.append(charge)
    return charges


def cost_notices(control_root: Path, ledger: list[dict], rates: dict[str, Any],
                 *, rows: list[dict] | None = None) -> list[str]:
    providers = {row["operation_id"]: row["provider"] for row in ledger}
    recent = defaultdict(lambda: deque(maxlen=5))
    for row in _usage_rows(control_root) if rows is None else rows:
        kind = providers.get(row["operation_id"])
        if kind is not None:
            recent[kind].append(row)
    notices = []
    for kind, calls in sorted(recent.items()):
        amounts = [row["reported_usage"].get("reported_cost_usd") for row in calls]
        if len(amounts) != 5 or any(amount is None for amount in amounts):
            continue
        average = sum(Decimal(str(amount)) for amount in amounts) / 5
        rate = Decimal(str(rates.get(kind, calls[-1]["reserved_usd"])))
        if average > rate * 2:
            label, setting = ("lesson drafting", "lessons.draft.cost_usd") if kind == "lesson_draft" else (
                kind, f"operation_cost_usd.{kind}")
            notices.append(f"The last five {label} calls reported an average of ${average:,.2f}. "
                           f"That is more than twice the flat rate of ${rate:,.2f}. "
                           f"Consider raising {setting}.")
    return notices


def _from_records(control_root: Path, phase: int, reserved: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for record in phase_records(control_root, phase):
        if record["problem"] or record["footer"] is None:
            continue
        adapter = usage_of(record)
        rows.append({"phase": phase, "cli": adapter.name,
                     "reserved_usd": reserved.get(record["header"]["operation"]),
                     "reported_usage": reported_usage(adapter.name, adapter.usage)})
    return rows


def _sum_dollars(values: list[int | float | None]) -> Decimal | None:
    known = [Decimal(str(value)) for value in values if value is not None]
    if not known:
        return None
    return sum(known, Decimal(0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _group(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_cli = defaultdict(list)
    for row in rows:
        by_cli[row["cli"]].append(row["reported_usage"])
    reported = [row["reported_usage"].get("reported_cost_usd") for row in rows]
    tokens = {}
    for cli, usages in sorted(by_cli.items()):
        counts = {}
        for field in TOKEN_FIELDS:
            known = [usage[field] for usage in usages if field in usage]
            counts[field] = sum(known) if known else None
        counts["calls_without_usage"] = sum(usage["source"] == "not_reported" for usage in usages)
        tokens[cli] = counts
    return {"calls": len(rows), "flat_usd": _sum_dollars([row["reserved_usd"] for row in rows]),
            "reported_usd": _sum_dollars(reported), "missing_reported_dollars": any(v is None for v in reported),
            "tokens_by_cli": tokens}


def _print_group(label: str, group: dict[str, Any]) -> None:
    def dollars(amount: Decimal | None) -> str:
        return "not reported" if amount is None else f"${amount:.2f}"

    print(f"{label} | Calls {group['calls']} | Flat {dollars(group['flat_usd'])} | Reported {dollars(group['reported_usd'])}")
    for cli, usage in group["tokens_by_cli"].items():
        counts = [f"{name} {usage[field]:,}" if usage[field] is not None else f"{name} not reported"
                  for field, name in TOKEN_FIELDS.items()]
        print(f"  {cli} tokens | " + " | ".join(counts))
        if missing := usage["calls_without_usage"]:
            print(f"  {cli} calls without reported usage {missing}")


def cost_report(control_root: Path, rates: dict[str, Any] | None = None, *,
                details: bool = False) -> dict[str, Any]:
    phases = defaultdict(list)
    rows = _usage_rows(control_root)
    for row in rows:
        phases[row["phase"]].append(row)
    record_phases = {int(path.name[6:]) for path in (control_root / "records").glob("phase-*")
                     if path.is_dir() and path.name[6:].isdigit()}
    fallback = record_phases - phases.keys()
    ledger = BudgetLedger(control_root, daily_limit=0)
    entries = ledger._entries() if rows or fallback or details else []
    recovery = []
    if fallback:
        reserved = {row["operation_id"]: row["cost_usd"] for row in entries}
        for phase in sorted(fallback):
            phases[phase].extend(_from_records(control_root, phase, reserved))
        recovery = ["Read from agent records for phases " + ", ".join(map(str, sorted(fallback))) + ".",
                    "Pruned attempts are missing from those phases."]
    total_rows = [row for phase_rows in phases.values() for row in phase_rows]
    report = {"phases": {phase: _group(group) for phase, group in sorted(phases.items())},
              "total": _group(total_rows), "today": None,
              "notices": recovery + cost_notices(control_root, entries, rates or {}, rows=rows)}
    if not fallback and all(row.get("at") for row in rows):
        today = datetime.now(timezone.utc).date().isoformat()
        report["today"] = _group([row for row in rows if row["at"].startswith(today)])
    if details:
        report["details"] = {"reservations": entries, "usage": rows, "ledger_exists": ledger.path.is_file(),
                             "draft_charges": _draft_charges(control_root)}
    return report


def print_costs(control_root: Path, rates: dict[str, Any] | None = None) -> None:
    report = cost_report(control_root, rates)
    entries = BudgetLedger(control_root, daily_limit=0)._entries()
    draft_ids = {row["operation_id"] for row in entries if row["provider"] == "lesson_draft"}
    draft_charges = defaultdict(list)
    for row in entries:
        if row["operation_id"].removesuffix(":topup") in draft_ids:
            draft_charges[row["phase"]].append(row["cost_usd"])
    notices = report["notices"]
    if notices and notices[0].startswith("Read from agent records"):
        print(notices[0])
        print(notices[1])
        notices = notices[2:]
    for phase in sorted(report["phases"].keys() | draft_charges.keys()):
        if phase in report["phases"]:
            _print_group(f"Phase {phase}" if phase else "Practice imports", report["phases"][phase])
        if phase in draft_charges:
            label = f"Lesson drafting about phase {phase}" if phase else "Practice import drafting"
            print(f"  {label} | Charged ${_sum_dollars(draft_charges[phase]):.2f}")
    _print_group("Total", report["total"])
    for notice in notices:
        print(notice)
