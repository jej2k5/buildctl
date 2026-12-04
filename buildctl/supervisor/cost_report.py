"""Read the usage log and summarize the available build history."""
from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal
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
    return "$" + format(total, f".{max(2, -total.as_tuple().exponent)}f")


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


def print_costs(control_root: Path) -> None:
    phases = defaultdict(list)
    for row in _usage_rows(control_root):
        phases[row["phase"]].append(row)
    record_phases = {int(path.name[6:]) for path in (control_root / "records").glob("phase-*")
                     if path.is_dir() and path.name[6:].isdigit()}
    fallback = record_phases - phases.keys()
    if fallback:
        ledger = BudgetLedger(control_root, daily_limit=0)
        reserved = {row["operation_id"]: row["cost_usd"] for row in ledger._entries()}
        for phase in sorted(fallback):
            phases[phase].extend(_from_records(control_root, phase, reserved))
        print("Read from agent records for phases " + ", ".join(map(str, sorted(fallback))) + ".")
        print("Pruned attempts are missing from those phases.")
    for phase, rows in sorted(phases.items()):
        _print_group(f"Phase {phase}", rows)
    _print_group("Total", [row for rows in phases.values() for row in rows])
