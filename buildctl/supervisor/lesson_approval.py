"""Operator decisions and their CLI read models."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import json
import os
import subprocess
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from .evidence import canonical
from .git import GitManager
from .lesson_files import LessonError, new_lesson, parse_lesson, read_lesson
from .lesson_layout import LESSONS_DIR, project_short_name, validate_shared_repository
from .lesson_pending import PendingLessons, next_id, publish_lesson
from .lesson_requests import LessonRequestStore
from .project_history import project_remote
from .safety import redact
from .state import StateStore, SupervisorLocked

COMMANDS = {"drafts", "decide", "pending", "apply", "practice"}
DEFAULT_ROLES = ("implementer", "reviewer")


def add_approval_commands(commands) -> None:
    for name, help_text in (
        ("drafts", "list lesson drafts and their evidence"),
        ("pending", "list lessons waiting to be applied"),
        ("apply", "move pending lessons into the project"),
        ("decide", "approve or decline a lesson draft"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--json", action="store_true")
        if name == "decide":
            command.add_argument("draft")
            command.add_argument("answer", choices=("approve", "decline"))
            command.add_argument("--nonce", required=True)
            command.add_argument("--edit", type=Path)
            command.add_argument("--note")
    practice = commands.add_parser("practice", help="write an operator's practice")
    new = practice.add_subparsers(dest="practice_command", required=True).add_parser("new")
    new.add_argument("--title", required=True)
    new.add_argument("--body", required=True, type=Path)
    new.add_argument("--check", required=True)
    new.add_argument("--paths", nargs="+", default=("**",))
    new.add_argument("--languages", nargs="+", default=("any",))
    new.add_argument("--roles", nargs="+", default=DEFAULT_ROLES)
    new.add_argument("--shared", action="store_true")
    new.add_argument("--checkout")


def _day() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _reason(exc: Exception) -> str:
    if isinstance(exc, SupervisorLocked):
        return "The supervisor is busy. Try again when it stops."
    return redact(str(exc), limit=500)


def _apply_reason(store: StateStore) -> str | None:
    if not store.directory.exists():
        return None
    try:
        with store.lock_when_stopped():
            return None
    except (RuntimeError, OSError) as exc:
        return _reason(exc)


def _drafts(requests: LessonRequestStore, journal: dict) -> dict:
    approved = {entry["draft"] for entry in journal["entries"].values()}
    return {
        key: {**request, "id": key, "nonce": hashlib.sha256(canonical([key, request])).hexdigest()}
        for key, request in requests.read_requests().items()
        if key not in approved and request.get("draft_status") == "drafted" and isinstance(request.get("draft"), str)
    }


def _decide(args, root: Path, pending: PendingLessons) -> dict:
    journal = pending.read()
    draft = _drafts(pending.store, journal).get(args.draft)
    if draft is None or not hmac.compare_digest(args.nonce.encode(), draft["nonce"].encode()):
        raise LessonError("This draft changed or was already decided. Run `buildctl lessons drafts --json` again.")
    if args.answer == "decline":
        if args.edit is not None:
            raise LessonError("Use --edit only when approving a draft.")
        pending.store.decline(args.draft, args.note or "Declined by the operator.")
        return {"draft": args.draft, "decision": "declined"}

    original = parse_lesson(pending.store.folder / "requests.json", draft["draft"].encode())
    source = read_lesson(args.edit) if args.edit is not None else original
    lesson_id = pending.project_id(root, journal)
    lesson = new_lesson(Path(f"{lesson_id}.md"), id=lesson_id, title=source.title, kind="lesson",
                        status="active", decided=_day(), check=source.check, languages=source.languages,
                        paths=source.paths, roles=source.roles, body=source.body, evidence=original.evidence)
    pending.add(journal, lesson, draft=args.draft, note=args.note)
    return {"draft": args.draft, "decision": "approved", "lesson": lesson_id}


def _practice(args, root: Path, checkout: Path | None, pending: PendingLessons) -> str:
    name = subprocess.run(["git", "-C", str(root), "config", "--get", "user.name"],
                          capture_output=True, text=True, check=False).stdout.strip()
    if checkout is None:
        journal = pending.read()
        lesson_id = pending.project_id(root, journal)
    else:
        config_path = root / "build.yaml"
        config = json.loads(config_path.read_text()) if config_path.is_file() else {}
        short_name = project_short_name(config, project_remote(GitManager(root, config)) or root.name)
        lessons, _ = validate_shared_repository(checkout)
        lesson_id = next_id(f"S-{short_name}-", (lesson.id for lesson in lessons))
    lesson = new_lesson(args.body, id=lesson_id, title=args.title, kind="practice",
                        status="active", decided=_day(), check=args.check, languages=args.languages,
                        paths=args.paths, roles=args.roles, body=args.body.read_text(encoding="utf-8"),
                        decided_by=name or getpass.getuser())
    if checkout is None:
        pending.add(journal, lesson)
    else:
        publish_lesson(checkout / LESSONS_DIR / f"{lesson_id}.md", lesson.raw)
    return lesson_id


def _print_drafts(drafts: list[dict]) -> None:
    if not drafts:
        print("No lesson drafts are waiting for a decision.")
    for draft in drafts:
        print(draft["id"])
        for item in draft["evidence"]:
            claim = item["finding"].get("claim") or item["finding"]["kind"]
            summary = item.get("handoff_summary") or ""
            detail = f"{claim} {summary}".strip()
            print(f"  Phase {item['phase']}, attempt {item['attempt']}: " +
                  "".join(char for char in detail if char.isprintable()))
        print("".join(char for char in draft["draft"] if char in "\n\t" or char.isprintable()))


def _list(command: str, store: StateStore, pending: PendingLessons, as_json: bool) -> dict:
    journal = pending.read()
    reason = _apply_reason(store)
    if command == "drafts":
        rows = list(_drafts(pending.store, journal).values())
        if not as_json:
            _print_drafts(rows)
    else:
        rows = [{"id": key, **entry} for key, entry in journal["entries"].items() if "text" in entry]
        if not as_json:
            for row in rows:
                print(row["id"])
            if not rows:
                print("No lessons are waiting to be applied.")
            if reason:
                print(reason)
    return {command: rows, "apply_allowed": reason is None, "apply_reason": reason}


def approval_command(args: argparse.Namespace, resolve_repository: Callable[[str | None], Path],
                     control_root_for: Callable[[Path], Path]) -> int:
    command = args.lesson_command
    as_json = getattr(args, "json", False)
    try:
        root = resolve_repository(args.repo)
        store = StateStore(control_root_for(root))
        if store.directory.is_relative_to(root):
            raise LessonError("Choose a buildctl control folder outside the project.")
        pending = PendingLessons(store.directory)
        if command in {"drafts", "pending"}:
            result = _list(command, store, pending, as_json)
        elif os.environ.get("BUILDCTL_SUBPROCESS_ROLE") or os.environ.get("BUILDCTL_GATE_PROCESS") == "1":
            raise LessonError("Only an operator can change lessons.")
        elif args.dry_run:
            result = {"dry_run": True}
            if not as_json:
                print("Dry run. No lessons changed.")
        else:
            result = _mutate(args, root, store, pending, resolve_repository, control_root_for)
    except (ValueError, RuntimeError, OSError) as exc:
        if not as_json:
            raise LessonError(_reason(exc)) from exc
        print(json.dumps({"ok": False, "reason": _reason(exc)}))
        return 2
    if as_json:
        print(json.dumps({"ok": True, **result}))
    return 0


def _mutate(args, root, store, pending, resolve_repository, control_root_for) -> dict:
    if args.lesson_command == "apply":
        with store.lock_when_stopped():
            applied = pending.apply(root)
        if not args.json:
            print(f"Applied {', '.join(applied)}. Commit the lesson changes and pin the new commit."
                  if applied else "No lessons are waiting to be applied.")
        return {"applied": applied}
    if args.lesson_command == "decide":
        with store.lock(record_owner=False):
            result = _decide(args, root, pending)
        if not args.json:
            print(f"Queued {result['lesson']} for apply." if args.answer == "approve" else "Draft declined.")
        return result
    if args.shared != (args.checkout is not None):
        raise LessonError("Use --shared and --checkout PATH together.")
    if args.shared:
        checkout = resolve_repository(args.checkout)
        if checkout == root:
            raise LessonError("Choose a separate shared checkout.")
        checkout_store = StateStore(control_root_for(checkout))
        if checkout_store.directory.is_relative_to(checkout):
            raise LessonError("Choose a buildctl control folder outside the shared checkout.")
        with checkout_store.lock_when_stopped():
            lesson_id = _practice(args, root, checkout, pending)
        print(f"Wrote {lesson_id} in the shared checkout.")
    else:
        with store.lock(record_owner=False):
            lesson_id = _practice(args, root, None, pending)
        print(f"Queued {lesson_id} for apply.")
    return {"lesson": lesson_id}
