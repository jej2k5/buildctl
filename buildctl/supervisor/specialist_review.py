from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .git import GitSafetyError, json_like
from .operations import PaidOperation
from .review import accumulate_findings, normalize_finding_identities, validate_review
from .safety import digest_file, ensure_safe_relative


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
                                   and not item.get("review_source")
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
                   register: dict[str, Any], snapshot_digest: str) -> list[dict[str, Any]]:
    candidate = register.copy()
    reports = []
    routed_reviewers: dict[str, set[tuple[str | None, str | None]]] = {}
    for call in calls:
        for item in call.evidence["coverage"]:
            routed_reviewers.setdefault(item["path"], set()).update({(call.name, None), (None, "combining")})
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
        reports.append({**report, "assignment": _reviewer_label(call.name)})
    register.update(candidate)
    return reports
