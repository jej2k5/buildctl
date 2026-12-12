"""Measure lesson use and repeat problems from project history."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from itertools import chain

from .history_read import history_date, read_project_history
from .lesson_repeats import evidence_signatures, finding_signatures, normalized_words
from .project_history import history_text

UNKNOWN_DATE = datetime.min.replace(tzinfo=timezone.utc)
DISMISSED = ("dismissed", "dropped", "operator_accepted")


def _rows(record, key, row_type):
    rows = record.get(key)
    return (row for row in rows if isinstance(row, row_type)) if isinstance(rows, list) else ()


def _date(entry):
    started = history_date(entry.get("started_at"))
    return started if started != UNKNOWN_DATE else history_date(entry.get("ended_at"))


def _evidence_matches(evidence, entry, fields):
    if (evidence.project, evidence.phase) != (entry["project_id"], entry["phase"]):
        return False
    ref = f"{entry['machine_id']}/phase-{entry['phase']}-attempt-{entry['attempt']}"
    if evidence.kind == fields["kind"] and evidence.ref in (ref, fields["claim"], fields["claim_key"]):
        return True
    words = normalized_words(evidence.ref)
    return (evidence.kind == "finding-claim" and bool(words)
            and words == normalized_words(fields["claim"] or ""))


def _connected(seeds, neighbors):
    known = set(seeds)
    pending = list(known)
    while pending:
        for signature in neighbors.get(pending.pop(), set()) - known:
            known.add(signature)
            pending.append(signature)
    return known


def _findings(credentials, entries):
    for index, entry in enumerate(entries):
        for finding in _rows(entry, "findings", dict):
            fields = {key: history_text(finding.get(key), credentials)
                      for key in ("kind", "claim", "claim_key", "path")}
            signatures = finding_signatures(fields, "lesson-evidence")
            yield index, finding, fields, signatures


def _counts(matches):
    return {
        "count": len(matches),
        "first_review": sum(stage is False for stage in matches.values()),
        "after_fix_round": sum(stage is True for stage in matches.values()),
        "unknown_timing": sum(stage is None for stage in matches.values()),
    }


def _measure(lesson, entries, dates, findings, neighbors, today):
    deliveries = [index for index, entry in enumerate(entries)
                  for call in _rows(entry, "lesson_calls", dict)
                  if lesson.id in _rows(call, "lesson_ids", str)]
    pinned = min(deliveries, default=len(entries))
    seeds = set()
    if lesson.evidence:
        for item in lesson.evidence:
            if keys := evidence_signatures(item.ref):
                seeds.update(keys)
            else:
                for index, finding, fields, keys in findings:
                    if finding.get("verdict") != "resolved" and _evidence_matches(item, entries[index], fields):
                        seeds.update(keys)
    signatures = _connected(seeds, neighbors)

    citations = {}
    before, after = {}, {}
    for index, finding, fields, keys in findings:
        cited = finding.get("lesson_id") == lesson.id
        identity = (index, fields["kind"], fields["claim_key"] or fields["claim"], fields["path"])
        verdict = finding.get("verdict")
        stage = finding.get("after_fix_round")
        timing = stage if type(stage) is bool else None
        overruled = finding.get("overruled") is True or verdict in DISMISSED
        if cited:
            citations[identity] = citations.get(identity, False) or overruled
        if lesson.kind == "practice" or verdict == "resolved":
            continue
        matched = bool(signatures.intersection(keys))
        if index < pinned and matched:
            before.setdefault(identity, timing)
        elif index >= pinned and (cited or matched):
            after.setdefault(identity, timing)

    overrulings = sum(citations.values())
    result = {"delivered": len(deliveries), "cited": len(citations), "overruled": overrulings,
              "often_overruled": overrulings >= 3 and overrulings * 2 > len(citations)}
    if lesson.kind == "practice":
        return result

    matching_entries = chain(deliveries, (identity[0] for identity in citations))
    last_match = max((dates[index] for index in matching_entries), default=UNKNOWN_DATE)
    last_match = max(last_match, history_date(lesson.decided))
    if pinned == len(entries):
        trend = "Waiting for first delivery"
    elif not after:
        trend = "Gone" if before else "No matching findings"
    else:
        trend = "Fading" if len(after) < len(before) else "Still recurring"
    return {**result, "trend": trend, "before_pin": _counts(before), "after_pin": _counts(after),
            "unmatched_60_days": today - last_match >= timedelta(days=60)}


def measure_lessons(lessons, project, credentials, history, *,
                    clock=lambda: datetime.now(timezone.utc)):
    entries = sorted(
        (entry for entry in history if entry["project_id"] == project),
        key=lambda entry: (_date(entry), entry["machine_id"], entry["phase"], entry["attempt"]),
    )
    dates = [_date(entry) for entry in entries]
    findings = list(_findings(credentials, entries))
    neighbors = defaultdict(set)
    for _, finding, _, signatures in findings:
        if finding.get("verdict") != "resolved":
            for signature in signatures:
                neighbors[signature].update(signatures)
    today = clock()
    return {lesson.id: _measure(lesson, entries, dates, findings, neighbors, today)
            for lesson in lessons}


def project_measurements(git, lessons):
    project, credentials, history = read_project_history(git)
    return measure_lessons(lessons, project, credentials, history)


def measurement_text(measurement):
    text = (f"Delivered {measurement['delivered']} times, cited {measurement['cited']} times, "
            f"overruled {measurement['overruled']} times.")
    if "trend" in measurement:
        def counts(label, key):
            row = measurement[key]
            detail = f"{row['first_review']} on first review, {row['after_fix_round']} after a fix round"
            if row["unknown_timing"]:
                detail += f", {row['unknown_timing']} with unknown review timing"
            return f"{row['count']} {label} ({detail})"

        before = counts("before pinning", "before_pin")
        after = counts("after pinning", "after_pin")
        text += f" {measurement['trend']}. {before}, {after}."
        if measurement["unmatched_60_days"]:
            text += " No matching call in 60 days."
    if measurement["often_overruled"]:
        text += " Often overruled."
    return text
