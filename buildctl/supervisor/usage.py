"""Keep agent-reported usage separate from budget reservations."""
from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

from .budget import BudgetLedger

TOKEN_FIELDS = {
    "input_tokens": "input",
    "cached_input_tokens": "cached input",
    "cache_write_input_tokens": "cache write",
    "output_tokens": "output",
}


def reported_usage(cli: str, usage: Any) -> dict[str, Any]:
    if not isinstance(usage, dict):
        return {"source": "not_reported"}
    aliases = {}
    if cli == "claude":
        aliases = {"cached_input_tokens": "cache_read_input_tokens",
                   "cache_write_input_tokens": "cache_creation_input_tokens"}
    counts = {}
    for field in TOKEN_FIELDS:
        value = usage.get(aliases.get(field, field))
        if type(value) is int and value >= 0:
            counts[field] = value
    cost = usage.get("reported_cost_usd")
    if cli == "claude" and (type(cost) is int or type(cost) is float and math.isfinite(cost)) and cost >= 0:
        counts["reported_cost_usd"] = cost
    return {"source": "agent_reported", **counts} if counts else {"source": "not_reported"}


class UsageLog:
    def __init__(self, ledger: BudgetLedger):
        self.ledger = ledger
        self.path = ledger.path.with_name("usage.jsonl")
        self.operations: dict[Path, tuple[int, str]] = {}
        self._lock = Lock()

    def append(self, output: Path, role: str, cli: str, usage: Any, *, prompt_bytes: int | None = None) -> None:
        phase, operation_id = self.operations[output]
        reported = reported_usage(cli, usage)
        reserved = self.ledger.charge_reported(operation_id, reported.get("reported_cost_usd"))
        row = {"at": datetime.now(timezone.utc).isoformat(), "phase": phase,
               "operation_id": operation_id, "role": role, "cli": cli, "reserved_usd": reserved,
               "reported_usage": reported}
        if prompt_bytes is not None:
            row["prompt_bytes"] = prompt_bytes
        with self._lock, self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
