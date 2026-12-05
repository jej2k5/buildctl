"""Read the usage log and summarize the available build history."""
from __future__ import annotations

import json
from collections import defaultdict, deque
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
            notices.append(f"The last five {kind} calls reported an average of ${average:,.2f}. "
                           f"That is more than twice the flat rate of ${rate:,.2f}. "
                           f"Consider raising operation_cost_usd.{kind}.")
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


def _dollars(values: list[int | float | None]) -> str:
    known = [Decimal(str(value)) for value in values if value is not None]
    if not known:
        return "not reported"
    total = sum(known, Decimal(0))
    return "$" + format(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f")


def _print_group(label: str, rows: list[dict[str, Any]]) -> None:
    by_cli = defaultdict(list)
    for row in rows:
        by_cli[row["cli"]].append(row["reported_usage"])
    reserved = _dollars([row["reserved_usd"] for row in rows])
    reported = _dollars([row["reported_usage"].get("reported_cost_usd") for row in rows])
    print(f"{label} | Calls {len(rows)} | Flat {reserved} | Reported {reported}")
    for cli, usages in sorted(by_cli.items()):
        counts = []
        for field, name in TOKEN_FIELDS.items():
            known = [usage[field] for usage in usages if field in usage]
            count = f"{sum(known):,}" if known else "not reported"
            counts.append(f"{name} {count}")
        missing = sum(usage["source"] == "not_reported" for usage in usages)
        print(f"  {cli} tokens | " + " | ".join(counts))
        if missing:
            print(f"  {cli} calls without reported usage {missing}")


def print_costs(control_root: Path, rates: dict[str, Any] | None = None) -> None:
    phases = defaultdict(list)
    rows = _usage_rows(control_root)
    for row in rows:
        phases[row["phase"]].append(row)
    record_phases = {int(path.name[6:]) for path in (control_root / "records").glob("phase-*")
                     if path.is_dir() and path.name[6:].isdigit()}
    fallback = record_phases - phases.keys()
    ledger = BudgetLedger(control_root, daily_limit=0)
    entries = ledger._entries() if rows or fallback else []
    if fallback:
        reserved = {row["operation_id"]: row["cost_usd"] for row in entries}
        for phase in sorted(fallback):
            phases[phase].extend(_from_records(control_root, phase, reserved))
        print("Read from agent records for phases " + ", ".join(map(str, sorted(fallback))) + ".")
        print("Pruned attempts are missing from those phases.")
    for phase, phase_rows in sorted(phases.items()):
        _print_group(f"Phase {phase}", phase_rows)
    _print_group("Total", [row for phase_rows in phases.values() for row in phase_rows])
    for notice in cost_notices(control_root, entries, rates or {}, rows=rows):
        print(notice)
