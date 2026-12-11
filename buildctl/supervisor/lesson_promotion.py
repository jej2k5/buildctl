"""Promote project lessons and review suggestions to share them."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
from contextlib import ExitStack
from pathlib import Path

from .evidence import canonical
from .git import GitManager
from .lesson_approval import _reason
from .lesson_files import Evidence, Lesson, LessonError, new_lesson
from .lesson_history import checked_projects, listed_history, local_history
from .lesson_layout import LESSONS_DIR, project_short_name, read_project_lessons, read_project_registry, validate_shared_repository
from .lesson_pending import publish_lesson
from .lesson_projects import checkout_lock, shared_checkout_path, validate_checkout
from .lesson_repeats import evidence_ref, finding_signatures, normalized_words
from .lesson_requests import LessonRequestStore
from .phases import load_config
from .project_history import history_text, project_identity
from .state import StateStore


def add_promotion_commands(commands) -> None:
    promote = commands.add_parser("promote", help="write a project lesson in the shared checkout")
    promote.add_argument("id")
    promote.add_argument("--checkout", metavar="PATH")
    promote.set_defaults(json=False)
    suggestions = commands.add_parser("suggestions", help="review suggestions to share lessons")
    suggestions.add_argument("--json", action="store_true")
    suggestions.add_argument("--checkout", metavar="PATH")
    actions = suggestions.add_subparsers(dest="suggestion_action")
    decide = actions.add_parser("decide", help="approve or decline a suggestion")
    decide.add_argument("id")
    decide.add_argument("answer", choices=("approve", "decline"))
    decide.add_argument("--nonce", required=True)
    decide.add_argument("--checkout", metavar="PATH", default=argparse.SUPPRESS)
    decide.add_argument("--json", action="store_true", default=argparse.SUPPRESS)


def _shared_id(name: str, lesson: Lesson) -> str:
    return f"S-{name}-{lesson.id.removeprefix('L-')}"


def _publish(checkout: Path, lesson: Lesson, lesson_id: str, evidence=()) -> str:
    path = checkout / LESSONS_DIR / f"{lesson_id}.md"
    promoted = new_lesson(path, id=lesson_id, title=lesson.title, kind=lesson.kind,
                          status=lesson.status, decided=lesson.decided, check=lesson.check,
                          languages=lesson.languages, paths=lesson.paths, roles=lesson.roles,
                          body=lesson.body, decided_by=lesson.decided_by,
                          evidence=tuple(dict.fromkeys((*lesson.evidence, *evidence))))
    try:
        publish_lesson(path, promoted.raw)
    except FileExistsError as exc:
        raise LessonError(f"{lesson_id} already exists in the shared checkout.") from exc
    return lesson_id


def _history_ref(item: dict) -> str:
    return f"{item['machine_id']}/phase-{item['phase']}-attempt-{item['attempt']}"


def _observations(project: str, entries: list[dict], credentials: list[str]) -> list[dict]:
    unique = {}
    for entry in entries:
        for finding in entry["findings"]:
            if finding.get("paid_fix_round") is not True:
                continue
            fields = {key: history_text(finding.get(key), credentials)
                      for key in ("kind", "claim_key", "claim", "path")}
            signatures = finding_signatures(fields, "suggestion")
            if signatures:
                row = {"project": project, "phase": entry["phase"], "attempt": entry["attempt"],
                       "machine_id": entry["machine_id"], "finding": fields,
                       "lesson_id": finding.get("lesson_id"), "signatures": signatures}
                unique[canonical(row)] = row
    return [unique[key] for key in sorted(unique)]


def _cites(lesson: Lesson, row: dict) -> bool:
    if row["lesson_id"] == lesson.id:
        return True
    finding = row["finding"]
    refs = {_history_ref(row), evidence_ref(row), finding["claim_key"], finding["claim"]}
    for item in lesson.evidence:
        if (item.project, item.phase) != (row["project"], row["phase"]):
            continue
        if item.kind == finding["kind"] and item.ref in refs:
            return True
        if (item.kind == "finding-claim" and finding["claim"]
                and (words := normalized_words(item.ref)) and words == normalized_words(finding["claim"])):
            return True
    return False


def _suggestions(root: Path, checkout: Path, state: Path, project: str, credentials: list[str],
                 name: str, lessons: dict[str, Lesson], existing: set[str], records: list[dict]) -> dict:
    declines = LessonRequestStore(state).read_declines("suggestion")
    candidates = {lesson.id: lesson for lesson in lessons.values()
                  if lesson.kind == "lesson" and lesson.status == "active"
                  and _shared_id(name, lesson) not in existing}
    if not candidates or not any(record["id"] != project for record in records):
        return {}
    own = _observations(project, local_history(root, project), credentials)
    others = []
    for record in sorted(records, key=lambda item: item["name"]):
        entries, remote_credentials = listed_history(state, record)
        observations = _observations(record["id"], entries, remote_credentials)
        if record["id"] == project:
            own = list({canonical(row): row for row in own + observations}.values())
        else:
            others.extend(observations)

    suggestions = {}
    for lesson in candidates.values():
        group = hashlib.sha256(canonical([project, lesson.id])).hexdigest()
        if group in declines:
            continue
        local = [row for row in own if _cites(lesson, row)]
        signatures = {signature for row in local for signature in row["signatures"]}
        matches = [row for row in others if signatures.intersection(row["signatures"])]
        if not matches:
            continue
        matched = {signature for row in matches for signature in row["signatures"]}
        evidence = [row for row in local if matched.intersection(row["signatures"])] + matches
        suggestion = {"id": group, "lesson_id": lesson.id, "title": lesson.title,
                      "shared_id": _shared_id(name, lesson), "evidence": evidence}
        suggestion["nonce"] = hashlib.sha256(canonical([
            str(checkout), hashlib.sha256(lesson.raw).hexdigest(), suggestion,
        ])).hexdigest()
        suggestions[group] = suggestion
    return suggestions


def _result(args, resolve_repository, control_root_for) -> dict:
    listing = args.lesson_command == "suggestions" and args.suggestion_action is None
    if os.environ.get("BUILDCTL_SUBPROCESS_ROLE") or os.environ.get("BUILDCTL_GATE_PROCESS") == "1":
        raise LessonError("Only an operator can promote lessons or review promotion suggestions.")
    if args.dry_run:
        if not args.json:
            print("Dry run. No lesson changes or history fetches.")
        return {"dry_run": True}

    # Locate the checkout and reject invalid registry addresses before calling Git.
    if args.repo:
        candidate = Path(args.repo).resolve()
    else:
        cwd = Path.cwd()
        candidate = next((path for path in (cwd, *cwd.parents) if (path / ".git").exists()), cwd)
    path = candidate / "build.yaml"
    config = load_config(path) if path.is_file() else {}
    checkout = shared_checkout_path(candidate, config, args.checkout)
    if args.lesson_command == "suggestions":
        checked_projects(checkout, read_project_registry(checkout))
    root = resolve_repository(str(candidate))
    validate_checkout(checkout)
    if checkout.is_relative_to(root) or root.is_relative_to(checkout):
        raise LessonError("Choose a separate shared lesson checkout.")
    store = StateStore(control_root_for(root))
    checkout_store = StateStore(control_root_for(checkout))
    if any(state.is_relative_to(repo) for state in (store.directory, checkout_store.directory)
           for repo in (root, checkout)):
        raise LessonError("Choose a buildctl control folder outside both checkouts.")

    with ExitStack() as locks:
        if not listing:
            writes_lesson = args.lesson_command == "promote" or args.answer == "approve"
            if writes_lesson:
                locks.enter_context(checkout_store.lock_when_stopped())
                locks.enter_context(checkout_lock(checkout))
            if not writes_lesson or store.directory != checkout_store.directory:
                locks.enter_context(store.lock(record_owner=False))
        shared, registry = validate_shared_repository(checkout)
        records = checked_projects(checkout, registry) if args.lesson_command == "suggestions" else registry
        project, credentials = project_identity(GitManager(root, config))
        project = history_text(project)
        if not project:
            raise LessonError("Could not read this project's history identity.")
        registered = next((record["name"] for record in records if record["id"] == project), None)
        # Local identities derived from a commit or path hash have no readable short name.
        identity = root.name if project.startswith("local:") or "/" not in project else project
        name = registered or project_short_name(config, identity)
        if any(record["name"] == name and record["id"] != project for record in records):
            raise LessonError("Another project uses this short name. Set a different lessons.name in build.yaml.")
        lessons = {lesson.id: lesson for lesson in read_project_lessons(root / LESSONS_DIR, optional=True)
                   if lesson.id.startswith("L-")}
        if args.lesson_command == "promote":
            lesson = lessons.get(args.id)
            if lesson is None:
                raise LessonError(f"No project lesson has ID {args.id}. Run buildctl lessons list.")
            return {"lesson": _publish(checkout, lesson, _shared_id(name, lesson))}
        suggestions = _suggestions(root, checkout, store.directory, project, credentials, name,
                                   lessons, {lesson.id for lesson in shared}, records)
        if listing:
            return {"suggestions": list(suggestions.values())}
        suggestion = suggestions.get(args.id)
        if suggestion is None or not hmac.compare_digest(args.nonce.encode(), suggestion["nonce"].encode()):
            raise LessonError("This suggestion changed or was already decided. Run buildctl lessons suggestions again.")
        if args.answer == "decline":
            LessonRequestStore(store.directory).record_decline("suggestion", args.id, [], "Declined by the operator.")
            return {"decision": "declined"}
        extra = tuple(Evidence(row["project"], row["phase"], " ".join(row["finding"]["kind"].split()),
                               evidence_ref(row)) for row in suggestion["evidence"])
        return {"lesson": _publish(checkout, lessons[suggestion["lesson_id"]], suggestion["shared_id"], extra)}


def promotion_command(args, resolve_repository, control_root_for) -> int:
    try:
        result = _result(args, resolve_repository, control_root_for)
    except (ValueError, RuntimeError, OSError) as exc:
        if not args.json:
            raise LessonError(_reason(exc)) from exc
        print(json.dumps({"ok": False, "reason": _reason(exc)}))
        return 2
    if args.json:
        print(json.dumps({"ok": True, **result}))
    elif "lesson" in result:
        print(f"Wrote {result['lesson']} in the shared checkout. Review and commit it when ready.")
    elif "decision" in result:
        print("Suggestion declined.")
    elif "suggestions" in result:
        if not result["suggestions"]:
            print("No suggestions to share lessons.")
        for row in result["suggestions"]:
            title = "".join(char for char in row["title"] if char.isprintable())
            print(f"{row['id']}  {row['lesson_id']}  {title}")
            for evidence in row["evidence"]:
                finding = evidence["finding"]
                detail = finding["claim"] or finding["kind"]
                print(f"  {evidence['project']}, phase {evidence['phase']}, attempt {evidence['attempt']}  "
                      + " ".join(detail.split()))
    return 0
