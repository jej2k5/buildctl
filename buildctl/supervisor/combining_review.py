"""Combine partial reviews of the same delta."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .review import (CLEAN_COVERAGE_DISPOSITION, FINDING_COVERAGE_DISPOSITION,
                     NON_BLOCKING_FINDING_STATUSES, SEVERITY, TREATMENT, accumulate_findings,
                     finding_owner, normalize_finding_identities, validate_review)


def combine_reviews(partial_reviews: list[dict[str, Any]], outline: list[dict[str, Any]],
                    review: Callable[[dict[str, Any]], dict[str, Any]], expected: dict[str, Any],
                    register: dict[str, Any], snapshot_digest: str) -> dict[str, Any]:
    """Review boundaries between partial reviews. Chunked review can feed this same step."""
    report = review({"partial_reviews": partial_reviews, "review_outline": outline})
    validate_review(report, expected)
    for finding in report["findings"]:
        finding["review_source"] = "combining"
    normalize_finding_identities(report)
    # Each reviewer keeps ownership of its claims for later resolution and debate.
    owners = {path: set() for path, _, _ in expected["coverage"]}
    for finding in register.values():
        if finding["path"] in owners:
            owners[finding["path"]].add(finding_owner(finding))
    accumulate_findings(register, report, snapshot_digest, routed_reviewers=owners)
    return _merge_findings(report, partial_reviews)


def _merge_findings(report: dict[str, Any], partial_reviews: list[dict[str, Any]]) -> dict[str, Any]:
    reviews = [*partial_reviews, report]
    groups = {}
    for review in reviews:
        for finding in review["findings"]:
            groups.setdefault(finding["claim_key"], {})[finding["id"]] = finding

    findings, merges, references = [], [], {}
    for claim_key, group in groups.items():
        sources = list(group.values())
        primary = max(sources, key=lambda item: (
            item["status"] not in NON_BLOCKING_FINDING_STATUSES,
            SEVERITY[item["severity"]], TREATMENT[item["treatment"]],
        ))
        specialists = sorted({item["specialist"] for item in sources if "specialist" in item})
        findings.append({**primary, **({"specialists": specialists} if specialists else {})})
        references.update({item["id"]: primary["id"] for item in sources})
        if len(sources) > 1:
            merges.append({"claim_key": claim_key, "finding_id": primary["id"],
                           "source_finding_ids": list(group), "specialists": specialists})

    refs_by_path = {}
    for review in reviews:
        for item in review["coverage"]:
            refs_by_path.setdefault(item["path"], []).extend(references[ref] for ref in item["finding_refs"])
    coverage = []
    for item in report["coverage"]:
        refs = list(dict.fromkeys(refs_by_path[item["path"]]))
        disposition = item["disposition"]
        if refs and disposition == CLEAN_COVERAGE_DISPOSITION:
            disposition = FINDING_COVERAGE_DISPOSITION
        coverage.append({**item, "finding_refs": refs, "disposition": disposition})
    return {**report, "findings": findings, "coverage": coverage, "merges": merges}
