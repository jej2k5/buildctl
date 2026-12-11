"""The discovery record: an append-only, hash-chained event log per session.

The record is the source of truth. Proposal files are rendered from it and never written by
hand. Ids (D-n, Q-n, P-n, PH-n, RV-n, F-n) are assigned under the session lock, stored in the
event payload, and never reused, so replay is deterministic.
"""
from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import math
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

from buildctl.supervisor.audit import AuditChain
from buildctl.supervisor.operations import PaidOperation
from buildctl.supervisor.phases import DEFAULT_MAX_SPECIALISTS
from buildctl.supervisor.state import now

from .lessons import discovery_lessons

ROLES = ("owner", "operator")
CONFIDENCE = ("high", "medium", "low")
SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW")
LIST_FIELDS = ("required_files", "commands", "allowed_paths", "invariants")
# Keys the record owns. Everything else in build.yaml comes from the base snapshot.
ROADMAP_KEYS = ("phases", "milestones", "checkpoints")

# The manual's minimal configuration, without its roadmap. Used when the repository has no
# build.yaml yet. The operator tunes it in the session base before finalizing.
BUILTIN_BASE: dict[str, Any] = {
    "limits": {"max_phase_attempts": 6, "max_review_format_attempts": 4,
               "max_semantic_review_attempts": 10, "max_debate_rounds": 3, "max_phase_minutes": 120,
               "max_daily_cost_usd": 50.0, "max_consecutive_failures": 3},
    "operation_cost_usd": {"implementation": 2.0, "review": 2.0, "remediation": 2.0, "debate": 5.0},
    "governance_documents": [],
    "git": {"remote": "origin", "push": False, "create_pr": False, "merge": False,
            "integration_branch": "main"},
    "roles": {
        "implementer": {"network": True, "auth_mode": "host_cli", "credential_env": [],
                        "command": ["codex", "exec", "--ignore-user-config",
                                    "--dangerously-bypass-approvals-and-sandbox", "--json",
                                    "--output-last-message", "{output}", "{prompt}"]},
        "reviewer": {"vendor": "anthropic", "model_family": "claude", "prompt_lineage": "v1",
                     "protocol_version": "buildctl-review-v2", "network": True, "auth_mode": "host_cli",
                     "credential_env": [],
                     "command": ["claude", "-p", "{prompt}", "--no-session-persistence", "--tools",
                                 "Read,Grep,Glob", "--output-format", "stream-json", "--verbose"],
                     "context_documents": []},
        "arbiter": {"network": False, "auth_mode": "none", "credential_env": [], "mode": "interactive",
                    "command": ["agent-debate"]},
    },
    "phase_defaults": {
        "required_files": ["docs/HANDOFF_PHASE_{phase}.md"],
        "commands": [["{python}", "-m", "unittest", "discover", "-s", "tests"]],
        "invariants": ["no_credentials_in_source"],
        "claude_review_required": True, "debate_on_architecture_disagreement": True,
        "max_remediation_attempts": 4, "merge_policy": "auto",
        "allowed_paths": ["src/", "tests/", "pyproject.toml", "docs/HANDOFF_PHASE_{phase}.md"],
    },
}



OUTCOME_LIMIT = 160


def _outcome(value: Any, what: str = "outcome") -> str:
    """One plain line for the operator, rendered into docs/ROADMAP.md. Optional, so empty is allowed."""
    if value is None or value == "":
        return ""
    if not isinstance(value, str):
        raise RecordError(f"{what} must be text")
    value = " ".join(value.split())
    if len(value) > OUTCOME_LIMIT:
        raise RecordError(f"{what} must be one line of at most {OUTCOME_LIMIT} characters")
    return value


class RecordError(ValueError):
    """A request the record refuses. The message says what to fix."""


@dataclass(frozen=True)
class Identity:
    """Who is speaking. Pinned when the server or CLI starts, never taken from a tool argument."""
    name: str
    role: str

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise RecordError(f"role must be one of {', '.join(ROLES)}")
        if not self.name.strip():
            raise RecordError("identity needs a name")

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "role": self.role}


@dataclass
class State:
    amendment: dict[str, Any] | None = None
    repo: str = ""
    base: dict[str, Any] = field(default_factory=dict)
    started_at: str = ""
    thesis: dict[str, Any] | None = None
    principles: list[dict[str, Any]] = field(default_factory=list)
    decisions: dict[str, dict[str, Any]] = field(default_factory=dict)
    questions: dict[str, dict[str, Any]] = field(default_factory=dict)
    phases: list[dict[str, Any]] = field(default_factory=list)
    specialists: dict[str, dict[str, Any]] = field(default_factory=dict)
    withdrawn: dict[str, dict[str, Any]] = field(default_factory=dict)
    milestones: dict[str, Any] | None = None
    reviews: list[dict[str, Any]] = field(default_factory=list)
    accepted_risks: dict[str, dict[str, Any]] = field(default_factory=dict)
    finalized: list[dict[str, Any]] = field(default_factory=list)
    counters: dict[str, int] = field(default_factory=dict)
    sequence: int = 0
    lessons: dict[str, Any] = field(default_factory=dict)

    def current_decisions(self) -> list[dict[str, Any]]:
        return [item for item in self.decisions.values() if not item.get("superseded_by")]

    def phase(self, phase_id: str) -> dict[str, Any]:
        for item in self.phases:
            if item["id"] == phase_id:
                return item
        raise RecordError(f"unknown phase {phase_id}")

    def phase_number(self, index: int) -> int:
        if self.amendment:
            original = self.base["phases"]
            if index < len(original):
                return original[index]["number"]
            return original[-1]["number"] + index - len(original) + 1
        return index

    def require_editable(self, phase_id: str) -> None:
        phase = self.phase(phase_id)
        if self.amendment:
            number = self.phase_number(self.phases.index(phase))
            if reason := self.amendment["locked"].get(str(number)):
                raise RecordError(f"Phase {number} ({phase_id}) {reason}. It is read-only.")

    def finding(self, finding_id: str) -> dict[str, Any] | None:
        for review in self.reviews:
            for item in review["findings"]:
                if item["id"] == finding_id:
                    return item
        return None

    def as_dict(self) -> dict[str, Any]:
        return {"repo": self.repo, "started_at": self.started_at, "thesis": self.thesis,
                "principles": self.principles, "decisions": list(self.decisions.values()),
                "questions": list(self.questions.values()),
                "phases": [dict(item, number=self.phase_number(number)) for number, item in enumerate(self.phases)],
                **({"specialists": self.specialists} if self.specialists else {}),
                **({"amendment": {"commit": self.amendment["commit"],
                                   "read_only_phases": self.amendment["locked"]}} if self.amendment else {}),
                "withdrawn_phases": list(self.withdrawn.values()), "milestones": self.milestones,
                "reviews": self.reviews, "accepted_risks": list(self.accepted_risks.values()),
                **({"lessons": self.lessons["receipt"]} if self.lessons else {}),
                "finalized": self.finalized, "sequence": self.sequence}


def state_root(repo: Path) -> Path:
    override = os.environ.get("BUILDCTL_DISCOVER_STATE_DIR")
    if override:
        return Path(override).resolve()
    xdg = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    return xdg / "buildctl-discover" / hashlib.sha256(str(repo.resolve()).encode()).hexdigest()[:16]


def _text(value: Any, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RecordError(f"{what} must be non-empty text")
    return value.strip()


def _strings(value: Any, what: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise RecordError(f"{what} must be a list of non-empty strings")
    return list(value)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def normalize_acceptance(value: Any, allow_clear: bool = False) -> dict[str, Any]:
    """Each list field is {"add": [...]} (extend the defaults) or {"set": [...]} (replace them).

    buildctl replaces a default when a phase names the key, so the record has to say which one
    the speaker meant. merge_policy is a plain value. With `allow_clear` (a revision), a field
    given as null is kept as None: the caller removes it, so the phase falls back to the default."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise RecordError("acceptance must be an object")
    unknown = set(value) - {*LIST_FIELDS, "merge_policy"}
    if unknown:
        raise RecordError(f"unknown acceptance fields: {', '.join(sorted(unknown))}")
    result: dict[str, Any] = {}
    for name in LIST_FIELDS:
        if name not in value:
            continue
        entry = value[name]
        if entry is None and allow_clear:
            result[name] = None
            continue
        if not isinstance(entry, dict) or len(entry) != 1 or next(iter(entry)) not in ("add", "set"):
            raise RecordError(f"acceptance.{name} must be {{\"add\": [...]}} or {{\"set\": [...]}}")
        mode, items = next(iter(entry.items()))
        if name == "commands":
            if not isinstance(items, list) or not all(
                    isinstance(argv, list) and argv and all(isinstance(arg, str) for arg in argv) for argv in items):
                raise RecordError("acceptance.commands entries must be non-empty argv arrays of strings")
            items = [list(argv) for argv in items]
        else:
            items = _strings(items, f"acceptance.{name}.{mode}")
        result[name] = {mode: items}
    if "merge_policy" in value and value["merge_policy"] is None and allow_clear:
        result["merge_policy"] = None
    elif "merge_policy" in value:
        if value["merge_policy"] not in ("auto", "human"):
            raise RecordError("acceptance.merge_policy must be auto or human")
        result["merge_policy"] = value["merge_policy"]
    return result


def _set_picks(phase: dict[str, Any], picks: list[dict[str, str]]) -> None:
    if picks:
        phase["specialists"] = picks
    else:
        phase.pop("specialists", None)


def record_acceptance(entry: dict[str, Any]) -> dict[str, Any]:
    acceptance = entry.get("acceptance", {})
    return {key: {"set": value} if key in LIST_FIELDS else value
            for key, value in acceptance.items() if key in (*LIST_FIELDS, "merge_policy")}


def apply(state: State, event_type: str, payload: dict[str, Any], timestamp: str) -> None:
    """Replay one event. Validation happens before append; replay trusts the chain."""
    state.sequence += 1
    for key in ("id",):
        if key in payload:
            prefix, number = payload[key].rsplit("-", 1)
            state.counters[prefix] = max(state.counters.get(prefix, 0), int(number))
    by = payload.get("by")
    if event_type == "session_started":
        state.repo, state.base, state.started_at = payload["repo"], payload["base"], timestamp
        state.lessons = payload.get("lessons", {})
        if amendment := payload.get("amendment"):
            state.amendment = amendment
            for index, entry in enumerate(state.base["phases"], 1):
                state.phases.append({"id": f"PH-{index}", "name": entry["name"], "objective": "",
                                     "details": "", "outcome": "", "implements": [],
                                     "acceptance": record_acceptance(entry),
                                     "specialists": entry.get("specialists", [])})
            state.counters["PH"] = len(state.phases)
            state.specialists = {
                name: {**entry, "brief": amendment["briefs"][entry["brief"]]}
                for name, entry in state.base.get("specialists", {}).items()
            }
    elif event_type == "thesis_set":
        state.thesis = {"text": payload["text"], "by": by, "at": timestamp}
    elif event_type == "principle_added":
        state.principles.append({"id": payload["id"], "text": payload["text"], "by": by, "at": timestamp})
    elif event_type == "decision_recorded":
        state.decisions[payload["id"]] = {
            "id": payload["id"], "text": payload["text"], "section": payload["section"],
            "confidence": payload["confidence"], "supersedes": payload.get("supersedes"),
            "superseded_by": None, "deferred": None, "by": by, "at": timestamp}
        if payload.get("supersedes"):
            state.decisions[payload["supersedes"]]["superseded_by"] = payload["id"]
    elif event_type == "decision_deferred":
        state.decisions[payload["id"]]["deferred"] = {"reason": payload["reason"], "by": by, "at": timestamp}
    elif event_type == "question_added":
        state.questions[payload["id"]] = {"id": payload["id"], "text": payload["text"], "status": "open",
                                          "resolution": None, "by": by, "at": timestamp}
    elif event_type == "question_resolved":
        state.questions[payload["id"]].update(status="resolved", resolution={
            "text": payload["resolution"], "decisions": payload["decisions"], "by": by, "at": timestamp})
    elif event_type == "specialist_proposed":
        state.specialists[payload["name"]] = payload["entry"]
    elif event_type == "specialist_removed":
        name = payload["name"]
        del state.specialists[name]
        for phase in state.phases:
            picks = [pick for pick in phase.get("specialists", []) if pick["name"] != name]
            _set_picks(phase, picks)
    elif event_type == "phase_specialists_set":
        _set_picks(state.phase(payload["phase_id"]), payload["picks"])
    elif event_type == "phase_proposed":
        item = {"id": payload["id"], "name": payload["name"], "objective": payload["objective"],
                "details": payload.get("details", ""), "outcome": payload.get("outcome", ""),
                "implements": payload["implements"],
                "acceptance": payload["acceptance"], "by": by, "at": timestamp}
        position = payload.get("position")
        state.phases.insert(len(state.phases) if position is None else position, item)
    elif event_type == "phase_revised":
        state.phase(payload["id"]).update(payload["changes"])
    elif event_type == "phase_withdrawn":
        item = state.phase(payload["id"])
        state.phases.remove(item)
        state.withdrawn[item["id"]] = dict(item, withdrawn={"reason": payload["reason"], "by": by, "at": timestamp})
    elif event_type == "phases_reordered":
        index = {item["id"]: item for item in state.phases}
        state.phases = [index[phase_id] for phase_id in payload["order"]]
    elif event_type == "milestones_set":
        state.milestones = {"milestones": payload["milestones"], "checkpoints_before": payload["checkpoints_before"],
                            "mvp_completion": payload["mvp_completion"], "notes": payload.get("notes", {}),
                            "by": by, "at": timestamp}
    elif event_type == "review_completed":
        state.reviews.append({"id": payload["id"], "digest": payload["digest"], "reviewer": payload["reviewer"],
                              "findings": payload["findings"], "warnings": payload.get("warnings", []),
                              "by": by, "at": timestamp})
        for finding in payload["findings"]:
            prefix, number = finding["id"].rsplit("-", 1)
            state.counters[prefix] = max(state.counters.get(prefix, 0), int(number))
    elif event_type == "risk_accepted":
        state.accepted_risks[payload["target"]] = {"target": payload["target"], "reason": payload["reason"],
                                                   "by": by, "at": timestamp}
        if payload["target"] in state.questions:
            state.questions[payload["target"]]["status"] = "accepted_risk"
    elif event_type == "finalized":
        state.finalized.append({"digest": payload["digest"], "files": payload["files"], "by": by, "at": timestamp})
    else:
        raise RecordError(f"unknown event type in record: {event_type}")


class Session:
    """One discovery session. Every mutation validates, takes the lock and appends one event."""

    def __init__(self, directory: Path, *, clock: Callable[[], str] = now):
        self.directory = directory.resolve()
        self.chain = AuditChain(self.directory)
        self.lock_path = self.directory / "session.lock"
        self.proposal_dir = self.directory / "proposal"
        self.clock = clock

    @classmethod
    def for_repo(cls, repo: Path, name: str = "default", **kwargs: Any) -> "Session":
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", name):
            raise RecordError("session names use lowercase letters, digits and hyphens")
        return cls(state_root(repo) / "sessions" / name, **kwargs)

    @property
    def exists(self) -> bool:
        return self.chain.path.exists()

    @contextmanager
    def lock(self) -> Iterator[None]:
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def events(self) -> list[dict[str, Any]]:
        self.chain.verify()
        if not self.chain.path.exists():
            return []
        return [json.loads(line) for line in self.chain.path.read_text().splitlines()]

    def state(self) -> State:
        state = State()
        for entry in self.events():
            apply(state, entry["event_type"], entry["payload"], entry["timestamp"])
        if not state.started_at:
            raise RecordError("no discovery session here; run `buildctl-discover start` first")
        return state

    def _append(self, event_type: str, payload: dict[str, Any]) -> None:
        self.chain.append(self.clock(), event_type, payload)

    def _next(self, state: State, prefix: str) -> str:
        number = state.counters.get(prefix, 0) + 1
        state.counters[prefix] = number
        return f"{prefix}-{number}"

    def _mutate(self, fn: Callable[[State], tuple[str, dict[str, Any], Any]]) -> Any:
        with self.lock():
            state = self.state()
            if state.amendment:
                from .amendment import build_view, require_current

                with build_view(Path(state.repo)) as (progress, trust):
                    require_current(state.amendment, progress, trust)
                    event_type, payload, result = fn(state)
                    self._append(event_type, payload)
                    return result
            event_type, payload, result = fn(state)
            self._append(event_type, payload)
            return result

    # Session lifecycle

    def start(self, repo: Path, base: dict[str, Any], by: Identity, *, amend: bool = False,
              specialist_costs: list[float] | None = None) -> None:
        if by.role != "operator":
            raise RecordError("only the operator starts a session")
        if specialist_costs is not None and (not amend or len(specialist_costs) != 3
                                             or any(not math.isfinite(cost) or cost < 0
                                                    for cost in specialist_costs)):
            raise RecordError("--specialist-costs needs --amend and three nonnegative charges in USD.")
        amendment = None
        if amend:
            from .amendment import snapshot

            amendment = snapshot(repo)
            base = json.loads(amendment["roadmap"])
            if specialist_costs is not None:
                operations = (PaidOperation.REVIEW_SPECIALIST, PaidOperation.REVIEW_COMBINE,
                              PaidOperation.IMPLEMENT_BRIEF)
                base["operation_cost_usd"].update(zip((op.value for op in operations), specialist_costs))
        else:
            base = {key: copy.deepcopy(value) for key, value in base.items() if key not in ROADMAP_KEYS}
        with self.lock():
            if self.exists:
                raise RecordError(f"a session already exists at {self.directory}")
            lessons = amendment.pop("lessons", {}) if amendment else discovery_lessons(repo, repo, base)
            payload = {"repo": str(repo.resolve()), "base": base, "by": by.as_dict()}
            if lessons:
                payload["lessons"] = lessons
            if amendment:
                payload["amendment"] = amendment
            self._append("session_started", payload)
            # The fleet view names session folders by this, as it does buildctl state folders.
            record = {"path": str(repo.resolve()), "recorded_at": self.clock()}
            (self.directory / "repo.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")

    # Requirements

    def set_thesis(self, text: Any, by: Identity) -> None:
        payload = {"text": _text(text, "thesis"), "by": by.as_dict()}
        self._mutate(lambda state: ("thesis_set", payload, None))

    def add_principle(self, text: Any, by: Identity) -> str:
        text = _text(text, "principle")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            ident = self._next(state, "P")
            return "principle_added", {"id": ident, "text": text, "by": by.as_dict()}, ident
        return self._mutate(fn)

    def record_decision(self, text: Any, by: Identity, *, section: Any = "General", confidence: Any = "high",
                        supersedes: Any = None) -> str:
        text, section = _text(text, "decision"), _text(section, "section")
        if confidence not in CONFIDENCE:
            raise RecordError(f"confidence must be one of {', '.join(CONFIDENCE)}")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            if supersedes is not None:
                old = state.decisions.get(supersedes)
                if old is None:
                    raise RecordError(f"unknown decision {supersedes}")
                if old["superseded_by"]:
                    raise RecordError(f"{supersedes} is already superseded by {old['superseded_by']}")
            ident = self._next(state, "D")
            return "decision_recorded", {"id": ident, "text": text, "section": section, "confidence": confidence,
                                         "supersedes": supersedes, "by": by.as_dict()}, ident
        return self._mutate(fn)

    def defer_decision(self, decision_id: Any, reason: Any, by: Identity) -> None:
        reason = _text(reason, "reason")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            decision = state.decisions.get(decision_id)
            if decision is None or decision["superseded_by"]:
                raise RecordError(f"{decision_id} is not a current decision")
            return "decision_deferred", {"id": decision_id, "reason": reason, "by": by.as_dict()}, None
        self._mutate(fn)

    def add_open_question(self, text: Any, by: Identity) -> str:
        text = _text(text, "question")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            ident = self._next(state, "Q")
            return "question_added", {"id": ident, "text": text, "by": by.as_dict()}, ident
        return self._mutate(fn)

    def resolve_open_question(self, question_id: Any, resolution: Any, by: Identity, *,
                              decisions: Any = ()) -> None:
        resolution, decisions = _text(resolution, "resolution"), _strings(list(decisions), "decisions")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            question = state.questions.get(question_id)
            if question is None or question["status"] != "open":
                raise RecordError(f"{question_id} is not an open question")
            missing = [item for item in decisions if item not in state.decisions]
            if missing:
                raise RecordError(f"unknown decisions: {', '.join(missing)}")
            return "question_resolved", {"id": question_id, "resolution": resolution, "decisions": decisions,
                                         "by": by.as_dict()}, None
        self._mutate(fn)

    # Roadmap

    def propose_specialist(self, name: Any, paths: Any, skills: Any, reviewer_only: Any,
                           reason: Any, brief: Any, by: Identity) -> None:
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", name):
            raise RecordError("specialist names use lowercase letters, digits, hyphens and underscores")
        if not isinstance(reviewer_only, bool):
            raise RecordError("reviewer_only must be true or false")
        _text(brief, "brief")
        entry = {"paths": _strings(paths, "paths"), "skills": _strings(skills, "skills"),
                 "reviewer_only": reviewer_only, "reason": _text(reason, "reason"), "brief": brief}
        payload = {"name": name, "entry": entry, "by": by.as_dict()}
        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            if state.amendment:
                from .amend_render import specialist_path

                path = specialist_path(state, name)
                for other, existing in state.specialists.items():
                    if (other != name and specialist_path(state, other) == path
                            and existing["brief"] != brief):
                        raise RecordError(f"The brief at {path} is shared with specialist {other}. "
                                          "Give the proposed specialist a different name.")
            return "specialist_proposed", payload, None
        self._mutate(fn)

    def remove_specialist(self, name: Any, by: Identity) -> None:
        name = _text(name, "specialist name")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            if name not in state.specialists:
                raise RecordError(f"unknown specialist {name!r}")
            for phase in state.phases:
                if any(pick["name"] == name for pick in phase.get("specialists", [])):
                    state.require_editable(phase["id"])
            return "specialist_removed", {"name": name, "by": by.as_dict()}, None
        self._mutate(fn)

    def set_phase_specialists(self, phase_id: Any, picks: Any, by: Identity) -> None:
        if not isinstance(picks, list):
            raise RecordError("picks must be a list")
        clean = []
        names = set()
        for pick in picks:
            if not isinstance(pick, dict) or set(pick) != {"name", "reason"}:
                raise RecordError("each specialist pick must contain a name and a reason")
            name = _text(pick["name"], "specialist name")
            reason = _text(pick["reason"], "pick reason")
            if name in names:
                raise RecordError(f"specialist {name!r} is picked more than once")
            names.add(name)
            clean.append({"name": name, "reason": reason})

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            state.require_editable(phase_id)
            limit = state.base.get("limits", {}).get("max_specialists_per_phase", DEFAULT_MAX_SPECIALISTS)
            if type(limit) is not int or limit < 0:
                raise RecordError("limits.max_specialists_per_phase must be a whole number of at least zero")
            if len(clean) > limit:
                raise RecordError(f"a phase may pick at most {limit} specialists")
            for pick in clean:
                if pick["name"] not in state.specialists:
                    raise RecordError(f"unknown specialist {pick['name']!r}")
            return "phase_specialists_set", {"phase_id": phase_id, "picks": clean, "by": by.as_dict()}, None
        self._mutate(fn)

    def _check_phase_fields(self, state: State, name: str, implements: list[str], exclude: str | None) -> None:
        clash = [item["id"] for item in state.phases if item["id"] != exclude and slug(item["name"]) == slug(name)]
        if not slug(name):
            raise RecordError("phase name needs letters or digits")
        if clash:
            raise RecordError(f"phase name collides with {clash[0]}")
        missing = [item for item in implements if item not in state.decisions]
        if missing:
            raise RecordError(f"unknown decisions: {', '.join(missing)}")

    def propose_phase(self, name: Any, objective: Any, by: Identity, *, implements: Any = (),
                      acceptance: Any = None, details: Any = "", position: Any = None, outcome: Any = "") -> str:
        name, objective = _text(name, "phase name"), _text(objective, "objective")
        outcome = _outcome(outcome)
        implements, acceptance = _strings(list(implements), "implements"), normalize_acceptance(acceptance)
        if not isinstance(details, str):
            raise RecordError("details must be text")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            self._check_phase_fields(state, name, implements, None)
            if position is not None and (not isinstance(position, int) or not 0 <= position <= len(state.phases)):
                raise RecordError(f"position must be between 0 and {len(state.phases)}")
            if state.amendment and position is not None and position != len(state.phases):
                state.require_editable(state.phases[position]["id"])
                raise RecordError("Append new phases at the end of the pinned roadmap.")
            ident = self._next(state, "PH")
            return "phase_proposed", {"id": ident, "name": name, "objective": objective, "details": details.strip(),
                                      "outcome": outcome,
                                      "implements": implements, "acceptance": acceptance, "position": position,
                                      "by": by.as_dict()}, ident
        return self._mutate(fn)

    def revise_phase(self, phase_id: Any, changes: Any, by: Identity) -> None:
        if not isinstance(changes, dict) or not changes:
            raise RecordError("changes must be a non-empty object")
        unknown = set(changes) - {"name", "objective", "details", "outcome", "implements", "acceptance"}
        if unknown:
            raise RecordError(f"cannot revise: {', '.join(sorted(unknown))}")
        clean: dict[str, Any] = {}
        for key in ("name", "objective"):
            if key in changes:
                clean[key] = _text(changes[key], key)
        if "details" in changes:
            if not isinstance(changes["details"], str):
                raise RecordError("details must be text")
            clean["details"] = changes["details"].strip()
        if "outcome" in changes:
            clean["outcome"] = _outcome(changes["outcome"])
        if "implements" in changes:
            clean["implements"] = _strings(changes["implements"], "implements")
        if "acceptance" in changes:
            revised = normalize_acceptance(changes["acceptance"], allow_clear=True)

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            state.require_editable(phase_id)
            current = state.phase(phase_id)
            self._check_phase_fields(state, clean.get("name", current["name"]),
                                     clean.get("implements", current["implements"]), phase_id)
            changed = dict(clean)
            if "acceptance" in changes:
                # Revising one acceptance field keeps the others. It used to replace the whole
                # block: on MCPxy the keeper twice lost allowed_paths, then gate commands, for
                # phases it meant to touch one field of, and they fell back to the defaults.
                # A field given as null is cleared on purpose.
                merged = {**(current.get("acceptance") or {}), **revised}
                changed["acceptance"] = {key: value for key, value in merged.items() if value is not None}
            return "phase_revised", {"id": phase_id, "changes": changed, "by": by.as_dict()}, None
        self._mutate(fn)

    def withdraw_phase(self, phase_id: Any, reason: Any, by: Identity) -> None:
        reason = _text(reason, "reason")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            state.require_editable(phase_id)
            if state.amendment and state.phases.index(state.phase(phase_id)) < len(state.base["phases"]):
                raise RecordError("An amendment keeps pinned phase numbers. Use revise_phase to change this phase.")
            marks = state.milestones
            if marks:
                uses = [f"milestone {name}" for name, ident in marks["milestones"].items() if ident == phase_id]
                uses += ["a checkpoint"] if phase_id in marks["checkpoints_before"] else []
                uses += ["the MVP cut"] if marks["mvp_completion"] == phase_id else []
                if uses:
                    raise RecordError(f"{phase_id} is {', '.join(uses)}; call set_milestones without it first")
            return "phase_withdrawn", {"id": phase_id, "reason": reason, "by": by.as_dict()}, None
        self._mutate(fn)

    def reorder_phases(self, order: Any, by: Identity) -> None:
        order = _strings(order, "order")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            if sorted(order) != sorted(item["id"] for item in state.phases):
                raise RecordError("order must list every current phase id exactly once")
            if state.amendment:
                moved = [phase["id"] for index, phase in enumerate(state.phases[:len(state.base["phases"])])
                         if order[index] != phase["id"]]
                for ident in moved:
                    state.require_editable(ident)
                if moved:
                    raise RecordError("An amendment keeps pinned phases in their original order.")
            return "phases_reordered", {"order": order, "by": by.as_dict()}, None
        self._mutate(fn)

    def set_milestones(self, milestones: Any, checkpoints_before: Any, mvp_completion: Any, by: Identity,
                       notes: Any = None) -> None:
        if not isinstance(milestones, dict) or not all(
                isinstance(key, str) and re.fullmatch(r"[a-z][a-z0-9_-]*", key) and isinstance(value, str)
                for key, value in milestones.items()):
            raise RecordError("milestones map lowercase names to phase ids, e.g. {\"mvp\": \"PH-14\"}")
        checkpoints_before = _strings(list(checkpoints_before), "checkpoints_before")
        notes = {} if notes is None else notes
        if not isinstance(notes, dict) or not all(isinstance(k, str) for k in notes):
            raise RecordError("notes map a checkpoint (a phase id in checkpoints_before, or \"mvp\") to one line")
        notes = {key: _outcome(value, "checkpoint note") for key, value in notes.items()}

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            if state.amendment:
                raise RecordError("An amendment keeps the pinned milestones and checkpoints.")
            known = {item["id"] for item in state.phases}
            missing = [item for item in [*milestones.values(), *checkpoints_before, mvp_completion] if item not in known]
            if missing:
                raise RecordError(f"unknown phases: {', '.join(map(str, missing))}")
            stray = [key for key in notes if key != "mvp" and key not in checkpoints_before]
            if stray:
                raise RecordError(f"notes name no checkpoint: {', '.join(stray)}")
            payload = {"milestones": dict(milestones), "checkpoints_before": checkpoints_before,
                       "mvp_completion": mvp_completion, "by": by.as_dict()}
            if notes:
                payload["notes"] = notes
            return "milestones_set", payload, None
        self._mutate(fn)

    # Review, risk and finalization

    def record_review(self, digest: str, reviewer: dict[str, Any], findings: list[dict[str, Any]],
                      by: Identity, warnings: list[str] = ()) -> str:
        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            ident = self._next(state, "RV")
            numbered = []
            for finding in findings:
                numbered.append(dict(finding, id=self._next(state, "F")))
            return "review_completed", {"id": ident, "digest": digest, "reviewer": reviewer, "findings": numbered,
                                        "warnings": list(warnings), "by": by.as_dict()}, ident
        return self._mutate(fn)

    def accept_risk(self, target: Any, reason: Any, by: Identity) -> None:
        if by.role != "operator":
            raise RecordError("only the operator accepts a risk")
        reason = _text(reason, "reason")

        def fn(state: State) -> tuple[str, dict[str, Any], Any]:
            question = state.questions.get(target)
            if question is not None:
                if question["status"] != "open":
                    raise RecordError(f"{target} is not open")
            elif state.finding(target) is None:
                raise RecordError(f"{target} is neither an open question nor a review finding")
            return "risk_accepted", {"target": target, "reason": reason, "by": by.as_dict()}, None
        self._mutate(fn)

    def record_finalized(self, digest: str, files: list[str], by: Identity) -> None:
        """Append while the caller holds the session lock through finalization."""
        self._append("finalized", {"digest": digest, "files": files, "by": by.as_dict()})
