"""The deterministic gate. A proposal reaches the operator only when every rule passes."""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from buildctl.supervisor import skills
from buildctl.supervisor.budget import LimitExceeded
from buildctl.supervisor.governance import GOVERNANCE_PATHS, is_governance_path
from buildctl.supervisor.phases import ConfigurationError, load_config_text, merged_metadata
from buildctl.supervisor.safety import ensure_safe_relative

from .record import SEVERITIES, State
from .render import DECISIONS, config, contributed, digest, render, review_digest
from .specialists import extra_cost

BLOCKING = SEVERITIES[:2]


def referenced_governed_files(cfg: dict[str, Any]) -> list[str]:
    roles = cfg.get("roles", {})
    paths = [*cfg.get("governance_documents", []), *roles.get("reviewer", {}).get("context_documents", [])]
    for role, key in (("reviewer", "review_prompt"), ("implementer", "remediation_prompt")):
        if key in roles.get(role, {}):
            paths.append(roles[role][key])
    paths.extend(phase["prompt"] for phase in cfg.get("phases", []))
    paths.extend(cfg.get(section, {}).get(key)
                 for section, key in (("documentation", "brief"), ("python", "constraints"))
                 if isinstance(cfg.get(section, {}), dict))
    return [path for path in paths if isinstance(path, str)]


def validate(repo: Path, files: dict[str, bytes]) -> str | None:
    """`buildctl validate` on the proposal, in an overlay of the rendered files on top of the
    repository's own governed inputs that the base references."""
    try:
        cfg = json.loads(files["build.yaml"])
    except (KeyError, json.JSONDecodeError) as exc:
        return f"build.yaml did not render: {exc}"
    skill_files = []
    if cfg.get("skills"):
        try:
            problems = skills.validate(cfg, repo)
            if problems:
                return " ".join(problems)
            # Validate the complete folders in the repo. The overlay needs only their entry points.
            skill_files = [f"{path}/SKILL.md" for path in skills.declared(cfg).values()]
        except (AttributeError, OSError, TypeError, ValueError) as exc:
            return f"Could not validate skills: {exc}"
    with tempfile.TemporaryDirectory(prefix="buildctl-discover-") as name:
        root = Path(name)
        for path in [*referenced_governed_files(cfg), *skill_files]:
            if path in files:
                continue
            try:
                source = ensure_safe_relative(repo, path)
            except ValueError:
                continue  # validate_config reports the unsafe path
            if source.is_file():
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        for path, content in files.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        try:
            load_config_text(files["build.yaml"].decode(), root)
        except (ConfigurationError, KeyError, TypeError, ValueError) as exc:
            return str(exc) or type(exc).__name__
    return None


def _covers_governed(path: str, documents: list[str]) -> str | None:
    if path in ("", ".", "./") or path.startswith("/"):
        return "the whole repository"
    if is_governance_path(path, documents):
        return path
    if path.endswith("/"):
        for governed in (*GOVERNANCE_PATHS, *documents):
            if governed.startswith(path):
                return governed
    return None


def check(state: State, repo: Path, on_disk: dict[str, bytes]) -> dict[str, Any]:
    files = render(state)
    cfg = config(state)
    failures: list[dict[str, Any]] = []

    def fail(rule: str, message: str, *targets: str) -> None:
        failures.append({"rule": rule, "message": message, "targets": list(targets)})

    if not state.amendment and not state.thesis:
        fail("thesis", "No product thesis yet. Call set_thesis.")
    if not state.phases:
        fail("phases", "No phases yet. Call propose_phase.")
    if not state.amendment and state.milestones is None:
        fail("milestones", "No MVP cut or checkpoints yet. Call set_milestones.")

    problem = validate(repo, files)
    if problem:
        fail("validate", f"buildctl validate refuses the proposed build.yaml: {problem}")

    implemented = {ident for item in state.phases for ident in item["implements"]}
    for decision in state.current_decisions():
        if decision["id"] not in implemented and not decision["deferred"]:
            fail("coverage", f"{decision['id']} is implemented by no phase. Cite it from a phase, or defer it "
                 "with a reason.", decision["id"])

    inherited = len(state.base["phases"]) if state.amendment else 0
    for index, item in enumerate(state.phases):
        new_phase = index >= inherited
        number = state.phase_number(index)
        if new_phase and not item["implements"]:
            fail("citation", f"Phase {number} ({item['id']}) cites no decision.", item["id"])
        for ident in item["implements"]:
            decision = state.decisions.get(ident)
            if decision is None:
                fail("citation", f"Phase {number} ({item['id']}) cites unknown {ident}.", item["id"])
            elif decision["deferred"]:
                fail("citation", f"Phase {number} ({item['id']}) cites {ident}, which is deferred out of this "
                     "roadmap.", item["id"], ident)
            elif decision["superseded_by"]:
                fail("citation", f"Phase {number} ({item['id']}) cites {ident}, which {decision['superseded_by']} "
                     "superseded.", item["id"], ident)
        if new_phase and not contributed(item["acceptance"]):
            fail("acceptance", f"Phase {number} ({item['id']}) relies on the default acceptance alone. Add at least "
                 "one command or required file that proves this phase's own work.", item["id"])

    documents = list(cfg.get("governance_documents", []))
    defaults = {"required_files": [], "allowed_paths": [], "commands": [], "invariants": [],
                "merge_policy": "auto", **cfg.get("phase_defaults", {})}
    picked = set()
    for index, (item, entry) in enumerate(zip(state.phases, cfg["phases"])):
        number = entry["number"]
        picks = entry.get("specialists", [])
        picked.update(pick["name"] for pick in picks if isinstance(pick.get("name"), str))
        try:
            extra_cost(cfg, picks)
        except ConfigurationError:
            pass  # validate already checks roster membership.
        except LimitExceeded as exc:
            advice = ("Start an amendment with --specialist-costs." if state.amendment
                      else "Set the rates in the session base.")
            fail("specialist_cost", f"Phase {number} ({item['id']}) could not estimate extra cost ({exc}). "
                 f"{advice}", item["id"])
        if index < inherited and entry.get("acceptance") == state.base["phases"][index].get("acceptance"):
            continue
        for path in merged_metadata(defaults, entry)["allowed_paths"]:
            covered = _covers_governed(path, documents)
            if covered:
                fail("allowed_paths", f"Phase {number} ({item['id']}) may change `{path}`, which covers governed "
                     f"`{covered}`. A phase that touches a governed file fails.", item["id"])

    for name in sorted(state.specialists.keys() - picked):
        fail("unused_specialist", f"No phase picks specialist `{name}`. Pick it where needed or remove it.", name)

    for question in state.questions.values():
        if question["status"] == "open":
            fail("open_question", f"{question['id']} is still open: {question['text']} Resolve it, or the "
                 "operator accepts it as a risk.", question["id"])

    if not state.amendment and (DECISIONS not in documents
                                or DECISIONS not in cfg["roles"]["reviewer"].get("context_documents", [])):
        fail("governed_decisions", f"`{DECISIONS}` must be a governance document and reviewer context.")

    if not on_disk:
        fail("rendered", "The proposal has not been rendered.")
    elif on_disk != files:
        changed = sorted(set(on_disk) ^ set(files) | {path for path in files if on_disk.get(path) != files[path]})
        fail("rendered", "Proposal files differ from a fresh render of the record. Files are rendered, never "
             f"edited: {', '.join(changed)}")

    current = review_digest(files)
    if not state.reviews:
        fail("review", "No roadmap review yet. Call request_review.")
    else:
        latest = state.reviews[-1]
        if latest["digest"] != current:
            fail("review", f"The latest review ({latest['id']}) covers an earlier proposal. Call request_review "
                 "again.", latest["id"])
        else:
            for finding in latest["findings"]:
                if finding["severity"] in BLOCKING and finding["id"] not in state.accepted_risks:
                    fail("review", f"{finding['id']} ({finding['severity']}, {finding['target']}): "
                         f"{finding['summary']}", finding["id"], finding["target"])

    return {"passed": not failures, "digest": digest(files), "review_digest": current, "failures": failures}
