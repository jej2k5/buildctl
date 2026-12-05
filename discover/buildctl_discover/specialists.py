"""Paths and cost estimates for proposed specialists."""
from __future__ import annotations

from typing import Any

from buildctl.supervisor.budget import LimitExceeded, configured_cost
from buildctl.supervisor.operations import PaidOperation
from buildctl.supervisor.phases import ConfigurationError, SPECIALIST_BRIEF_DIRECTORY


def brief_path(name: str) -> str:
    return f"{SPECIALIST_BRIEF_DIRECTORY}{name}.md"


def extra_cost(config: dict[str, Any], picks: list[dict[str, str]]) -> float:
    """One review round and one set of implementer briefs, above a generalist review."""
    if not picks:
        return 0.0
    roster = config.get("specialists", {})
    for pick in picks:
        name = pick.get("name")
        if not isinstance(name, str) or name not in roster:
            raise ConfigurationError(f"Unknown specialist {name!r}")
    if not isinstance(config.get("operation_cost_usd"), dict):
        raise LimitExceeded("operation_cost_usd must map operations to rates")
    briefs = sum(not roster[pick["name"]]["reviewer_only"] for pick in picks)
    total = (len(picks) * configured_cost(config, PaidOperation.REVIEW_SPECIALIST)
             + configured_cost(config, PaidOperation.REVIEW_COMBINE))
    if briefs:
        total += briefs * configured_cost(config, PaidOperation.IMPLEMENT_BRIEF)
    return total


def estimate_line(config: dict[str, Any], picks: list[dict[str, str]]) -> str:
    try:
        return f"Estimated extra cost per attempt is ${extra_cost(config, picks):.2f}."
    except (ConfigurationError, LimitExceeded) as exc:
        return f"Extra cost is unavailable ({exc})."
