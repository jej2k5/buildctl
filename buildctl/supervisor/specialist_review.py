from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .git import GitSafetyError, json_like
from .operations import PaidOperation
from .review import (FINDING_COVERAGE_DISPOSITION, Transition, accumulate_findings,
                     normalize_finding_identities, reduce_review, validate_review)
from .safety import digest_file, ensure_safe_relative


VERDICT_ORDER = {"PASS": 0, "REMEDIATE": 1, "DEBATE": 2, "HUMAN_ESCALATION": 3}
DISPOSITION_ORDER = {**VERDICT_ORDER, "ADVANCE": 0}


@dataclass
class ReviewAssignment:
    name: str | None
    kind: str
    output: Path
    workspace: Path
    evidence: dict[str, Any]
    skills: tuple[str, ...]
    report: dict[str, Any] | None = None

    @property
    def paid_operation(self) -> PaidOperation:
        return PaidOperation.REVIEW if self.name is None else PaidOperation.REVIEW_SPECIALIST

    def stage(self, source: Path) -> None:
        # The sandbox expects a .git directory. This view has no repository or history.
        (self.workspace / ".git").mkdir(parents=True)
        for item in self.evidence["changed_files"]:
            if item["change_type"] == "deleted":
                continue
            target = ensure_safe_relative(self.workspace, item["path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ensure_safe_relative(source, item["path"]), target)
            if digest_file(target) != item["digest"]:
                raise GitSafetyError(f"File changed while staging review: {item['path']}")


def assignments(picks: tuple[str, ...], roster: dict[str, Any], evidence: dict[str, Any],
                snapshot: Path, directory: Path, output: Path, attempt: int) -> list[ReviewAssignment]:
    routing = evidence["review_routing"]
    names = list(dict.fromkeys(picks))
    if any("generalist" in reviewers for reviewers in routing.values()):
        names.append(None)
    round_number = output.stem.removeprefix("REVIEW_RESULT-")
    calls = []
    for index, name in enumerate(names, 1):
        reviewer = _reviewer_label(name)
        paths = {path for path, reviewers in routing.items() if reviewer in reviewers}
        scoped = {key: value for key, value in evidence.items() if key in {
            "delta_id", "digest", "governance_sha", "snapshot_digest", "base_sha", "phase", "reviewer",
            "review_outline",
        }}
        for key in ("changed_files", "coverage", "operator_rulings"):
            scoped[key] = [item for item in evidence[key] if item["path"] in paths]
        scoped["open_findings"] = [item for item in evidence["open_findings"] if item["path"] in paths
                                   and (item.get("specialist") == name or
                                        _reviewer_label(item.get("specialist")) not in routing[item["path"]])]
        scoped["diff"] = json_like(scoped["changed_files"])
        scoped["tests"] = "\n\n".join(item["content"] or "" for item in scoped["changed_files"]
                                       if item["path"].startswith("tests/"))
        scoped["gates"] = {"passed": evidence["gates"]["passed"]}
        if "documentation" in evidence:
            docs = evidence["documentation"]
            scoped["documentation"] = {key: docs[key] for key in ("skipped", "mode") if key in docs}
            if "result" in docs:
                scoped["documentation"]["result"] = {"status": docs["result"]["status"]}
                scoped["documentation"]["gates"] = {"passed": docs["gates"]["documentation"]["passed"]}
        scoped["review_assignment"] = reviewer
        entry = roster[name] if name is not None else {}
        if name is not None:
            scoped["specialist_brief"] = ensure_safe_relative(snapshot, entry["brief"]).read_text()
        kind = f"review-{round_number}-assignment-{index}"
        artifact = output.with_name(f"REVIEW_ASSIGNMENT-{attempt}-{round_number}-{index}.json")
        calls.append(ReviewAssignment(name, kind, artifact, directory / str(index), scoped,
                                      tuple(entry.get("skills", ()))))
    return calls


def _reviewer_label(name: str | None) -> str:
    return "generalist" if name is None else f"specialist:{name}"


def accept_reports(calls: list[ReviewAssignment], expected: dict[str, Any],
                   register: dict[str, Any], snapshot_digest: str) -> dict[str, Any]:
    candidate = register.copy()
    reports = []
    covered = {}
    routed_reviewers: dict[str, set[str | None]] = {}
    for call in calls:
        for item in call.evidence["coverage"]:
            routed_reviewers.setdefault(item["path"], set()).add(call.name)
    for call in calls:
        coverage = call.evidence["coverage"]
        identities = {(item["path"], item["digest"], item["change_type"]) for item in coverage}
        scoped_expected = {**expected, "coverage": identities,
                           "rebuilt_coverage": expected["rebuilt_coverage"] & identities}
        report = call.report
        validate_review(report, scoped_expected)
        if call.name is not None:
            for finding in report["findings"]:
                finding["specialist"] = call.name
            normalize_finding_identities(report)
        accumulate_findings(candidate, report, snapshot_digest, routed_reviewers=routed_reviewers)
        reports.append(report)
        for item in report["coverage"]:
            entry = covered.setdefault(item["path"], {**item, "finding_refs": []})
            entry["finding_refs"].extend(item["finding_refs"])
            if item["disposition"] == FINDING_COVERAGE_DISPOSITION:
                entry["disposition"] = FINDING_COVERAGE_DISPOSITION
    verdict = max((report["verdict"] for report in reports), key=VERDICT_ORDER.get)
    combined = {**reports[0], "verdict": verdict,
                "findings": [finding for report in reports for finding in report["findings"]],
                "coverage": list(covered.values())}
    register.update(candidate)
    return combined


def specialist_transition(calls: list[ReviewAssignment], report: dict[str, Any],
                          findings: list[dict[str, Any]], **policy: Any) -> Transition:
    transitions = [reduce_review(report=report, findings=findings, **policy)]
    local_policy = {**policy, "budget_available": True, "approvals_valid": True}
    for call in calls:
        paths = {item["path"] for item in call.evidence["coverage"]}
        local = [item for item in findings if item.get("specialist") == call.name and item["path"] in paths]
        transitions.append(reduce_review(report=call.report, findings=local, **local_policy))
    transition = max(transitions, key=lambda item: DISPOSITION_ORDER[item.disposition])
    if VERDICT_ORDER[report["verdict"]] > DISPOSITION_ORDER[transition.disposition]:
        return Transition("HUMAN_ESCALATION", "R1_SPECIALIST_HOLD", "a reviewer gave a stricter verdict")
    return transition
