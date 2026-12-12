"""Find repeat problems using the same rule for every machine.

Only findings marked as followed by a paid fix count. Match the same kind
and the same ordered words in either the claim key or claim. Strip paths,
numbers, and recognizable names such as quoted text, code identifiers,
and title-case words within a sentence. Shared signatures link findings
into a group. A group needs two distinct phase numbers across all machines.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable

from .evidence import canonical
from .history_read import read_project_history
from .lesson_requests import LessonRequestStore
from .project_history import history_text

DETAILS = re.compile(
    r'''"[^"\n]+"|(?<!\w)'[^'\n]+'(?!\w)|[\w./~\\:-]*[/\\][\w./~\\:-]+|\b\w+(?:\.\w+)+\b'''
    r"|\b\w*_\w*\b|\b\w*\d\w*\b|\b[a-z]+[A-Z]\w*\b"
)
WORDS = re.compile(r"[a-zA-Z]+")


def normalized_words(value: str) -> str:
    words = []
    for sentence in re.split(r"[.!?]\s+", DETAILS.sub(" ", value)):
        for index, word in enumerate(WORDS.findall(sentence)):
            if index == 0 or not word.istitle():
                words.append(word.lower())
    return " ".join(words)


def finding_signatures(fields: dict, scope: str) -> list[str]:
    kind = fields.get("kind")
    if not kind:
        return []
    claim_key = (fields.get("claim_key") or "").replace("_", "-")
    return sorted({hashlib.sha256(canonical([scope, kind, words])).hexdigest()
                   for value in (claim_key, fields.get("claim") or "")
                   if (words := normalized_words(value))})


def evidence_ref(row: dict) -> str:
    location = f"{row['machine_id']}/phase-{row['phase']}-attempt-{row['attempt']}"
    signatures = finding_signatures(row["finding"], "lesson-evidence")
    return location + "#" + ",".join(signatures) if signatures else location


def evidence_signatures(ref: str) -> set[str]:
    location, marker, values = ref.partition("#")
    if marker and re.fullmatch(r"[a-f0-9]{32}/phase-\d+-attempt-\d+", location):
        return {value for value in values.split(",") if re.fullmatch(r"[a-f0-9]{64}", value)}
    return set()


def repeat_groups(project: str, entries: Iterable[dict], credentials=()) -> dict[str, dict]:
    """Return groups in key order with deduplicated evidence in phase order."""
    parents: dict[str, str] = {}
    occurrences = []

    def root(key: str) -> str:
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    for entry in entries:
        findings = entry.get("findings")
        if entry.get("project_id") != project or not isinstance(findings, list):
            continue
        for finding in findings:
            if not isinstance(finding, dict) or finding.get("paid_fix_round") is not True:
                continue
            fields = {field: history_text(finding.get(field), credentials)
                      for field in ("kind", "claim_key", "claim", "rationale", "path", "verdict")}
            signatures = finding_signatures(fields, project)
            if not signatures:
                continue
            for key in signatures:
                parents.setdefault(key, key)
            roots = sorted({root(key) for key in signatures})
            for key in roots[1:]:
                parents[key] = roots[0]
            evidence = {
                "phase": entry["phase"], "attempt": entry["attempt"],
                "machine_id": entry["machine_id"], "finding": fields,
                "line": finding["line"] if type(finding.get("line")) is int else None,
                "started_at": history_text(entry.get("started_at"), credentials),
                "handoff_summary": history_text(entry.get("handoff_summary"), credentials),
            }
            occurrences.append((signatures[0], evidence))

    aliases = defaultdict(list)
    evidence_by_group = defaultdict(dict)
    for key in sorted(parents):
        aliases[root(key)].append(key)
    for key, evidence in occurrences:
        evidence_by_group[root(key)][canonical(evidence)] = evidence

    groups = {}
    for key in sorted(evidence_by_group):
        evidence = sorted(evidence_by_group[key].values(),
                          key=lambda item: (item["phase"], item["machine_id"], item["attempt"], canonical(item)))
        if len({item["phase"] for item in evidence}) >= 2:
            groups[key] = {"project_id": project, "signatures": aliases[key], "evidence": evidence}
    return groups


def collect_requests(git, store: LessonRequestStore) -> dict[str, dict]:
    """Fetch current history and save new requests. The caller holds the project lock."""
    project, credentials, entries = read_project_history(git)
    return store.add_requests(repeat_groups(project, entries, credentials))
