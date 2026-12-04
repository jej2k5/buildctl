from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .agents import AgentError, RoleRunner, TRUSTED_PREAMBLE, untrusted
from .phases import Phase
from .protocol import writing
from .safety import ensure_safe_relative


BRIEF_CHARACTER_LIMIT = 2000
OPERATION_PREFIX = "implement-brief-"


def brief_names(phase: Phase, roster: dict[str, Any]) -> tuple[str, ...]:
    return tuple(name for name in dict.fromkeys(getattr(phase, "specialists", ()))
                 if not roster[name].get("reviewer_only", False))


def brief_result(name: str, result: dict[str, Any]) -> dict[str, Any]:
    body = result.get("brief")
    if set(result) != {"brief"} or not isinstance(body, str) or not body.strip():
        raise AgentError("IMPLEMENT_BRIEF_OUTPUT_INVALID: Expected a non-empty brief string.")
    body = body.strip()
    try:
        body.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise AgentError("IMPLEMENT_BRIEF_OUTPUT_INVALID: The brief contains invalid Unicode.") from exc
    return {"specialist": name, "brief": body[:BRIEF_CHARACTER_LIMIT],
            "truncated": len(body) > BRIEF_CHARACTER_LIMIT}


def run_brief(runner: RoleRunner, snapshot: Path, phase: Phase, name: str, entry: dict[str, Any],
              output: Path, timeout: float) -> dict[str, Any]:
    prompt = (TRUSTED_PREAMBLE + "\nWrite a short brief for the implementer in the assigned area."
              " Read the phase prompt and repository. Describe what to watch for, what the repository"
              " already does, and which tests to add. Read only. Do not edit files or write code."
              f" Use at most {BRIEF_CHARACTER_LIMIT} characters.\n" + writing()
              + untrusted("phase_prompt", phase.prompt.read_text())
              + untrusted("specialist", json.dumps({"name": name, "paths": entry["paths"]}))
              + untrusted("pinned_specialist_brief", ensure_safe_relative(snapshot, entry["brief"]).read_text())
              + '\nPINNED OUTPUT CONTRACT\n{"brief": "Short advice for the implementer"}')
    result = runner.run("implementer", prompt, output, timeout, phase=phase.number,
                        extra_skills=tuple(entry.get("skills", ())), disable_helpers=True)
    return brief_result(name, result)
