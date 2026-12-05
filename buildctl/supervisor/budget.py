from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from threading import Lock
from typing import Any

from .operations import PaidOperation


class LimitExceeded(RuntimeError):
    pass


PHASE_COST_LIMIT = "PHASE_COST_LIMIT"


class PhaseCostExceeded(LimitExceeded):
    pass


def valid_amount(value: Any) -> bool:
    return type(value) is int and value >= 0 or type(value) is float and math.isfinite(value) and value >= 0


def _total(entries: list[dict]) -> Decimal:
    return sum((Decimal(str(item["cost_usd"])) for item in entries), Decimal(0))


def _dollars(amount: Decimal) -> str:
    whole, _, fraction = format(amount, ",f").partition(".")
    return f"${whole}.{fraction.rstrip('0').ljust(2, '0')}"


class BudgetLedger:
    def __init__(self, control_root: Path, daily_limit: float):
        self.path = control_root / "costs.jsonl"
        self.daily_limit = daily_limit
        self._lock = Lock()

    def _entries(self) -> list[dict]:
        with self._lock:
            return self._read_entries()

    def _read_entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        entries = []
        for number, line in enumerate(self.path.read_text().splitlines(), 1):
            try:
                item = json.loads(line)
                if set(item) != {"at", "provider", "phase", "operation_id", "cost_usd"}:
                    raise ValueError("unexpected fields")
                entries.append(item)
            except (ValueError, TypeError) as exc:
                raise LimitExceeded(f"budget ledger is corrupt at line {number}; refusing paid work") from exc
        return entries

    def spent_today(self) -> float:
        today = datetime.now(timezone.utc).date().isoformat()
        return float(_total([item for item in self._entries() if item["at"].startswith(today)]))

    def phase_spend(self, phase: int) -> Decimal:
        return _total([item for item in self._entries() if item["phase"] == phase])

    def reserve(self, provider: str, phase: int, operation_id: str, cost_usd: float,
                *, phase_limit: Decimal | None = None) -> None:
        self.reserve_batch([(provider, phase, operation_id, cost_usd)], phase_limit=phase_limit)

    def reserve_batch(self, reservations: list[tuple[str, int, str, float]],
                      *, phase_limit: Decimal | None = None) -> None:
        if reservations:
            with self._lock:
                self._reserve_batch(reservations, phase_limit)

    def _reserve_batch(self, reservations: list[tuple[str, int, str, float]],
                       phase_limit: Decimal | None) -> None:
        entries = self._read_entries()
        seen = {item["operation_id"] for item in entries}
        timestamp = datetime.now(timezone.utc).isoformat()
        spent = _total([item for item in entries if item["at"].startswith(timestamp[:10])])
        pending = []
        for provider, phase, operation_id, cost_usd in reservations:
            if operation_id not in seen:
                pending.append({"at": timestamp, "provider": provider, "phase": phase,
                                "operation_id": operation_id, "cost_usd": max(0.0, cost_usd)})
                seen.add(operation_id)
        if spent + _total(pending) > Decimal(str(self.daily_limit)):
            raise LimitExceeded(f"operation would exceed daily cost limit of ${self.daily_limit:.2f}")
        if phase_limit is not None:
            for phase in sorted({reservation[1] for reservation in reservations}):
                charged = _total([item for item in entries if item["phase"] == phase])
                needed = _total([item for item in pending if item["phase"] == phase])
                if charged + needed > phase_limit:
                    extra = charged + needed - phase_limit
                    raise PhaseCostExceeded(
                        f"Phase {phase} has been charged {_dollars(charged)} against its {_dollars(phase_limit)} limit. "
                        f"The next reservation needs {_dollars(needed)} more. "
                        f"It is {_dollars(extra)} over the limit.")
        if pending:
            self._append(pending)

    def charge_reported(self, operation_id: str, reported_usd: int | float | None) -> float:
        with self._lock:
            entries = self._read_entries()
            reserved = next(item for item in entries if item["operation_id"] == operation_id)
            cost = reserved["cost_usd"]
            topup_id = f"{operation_id}:topup"
            if reported_usd is not None and not any(item["operation_id"] == topup_id for item in entries):
                difference = Decimal(str(reported_usd)) - Decimal(str(cost))
                if difference > 0:
                    self._append([{"at": datetime.now(timezone.utc).isoformat(), "provider": "reported_topup",
                                   "phase": reserved["phase"], "operation_id": topup_id,
                                   "cost_usd": int(difference) if difference == difference.to_integral_value()
                                   else float(difference)}])
            return cost

    def _append(self, pending: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.path.open("a") as stream:
            stream.write("".join(json.dumps(item, sort_keys=True) + "\n" for item in pending))
            stream.flush()
            os.fsync(stream.fileno())


def configured_cost(config: dict[str, Any], operation: PaidOperation) -> float:
    costs = config.get("operation_cost_usd", {})
    if operation.value not in costs:
        raise LimitExceeded(f"missing cost configuration for paid operation: {operation.value}")
    value = costs[operation.value]
    if not isinstance(value, (int, float)) or value < 0:
        raise LimitExceeded(f"invalid cost configuration for paid operation: {operation.value}")
    return float(value)
