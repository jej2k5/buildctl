"""Read and decide lessons through the same JSON CLI in both screens."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from buildctl.buildctl import control_root_for
from buildctl.supervisor.lesson_files import LessonError, parse_lesson
from buildctl.supervisor.lesson_measuring import measurement_text

from . import cli
from .actions import Build, Refused

ANSWERS = (
    ("approve", "Approve", "Queue this draft for apply."),
    ("edit", "Edit and approve", "Queue the revised draft for apply."),
    ("decline", "Decline", "Close this draft."),
)


def plain(text: str) -> str:
    return "".join(char for char in text if char in "\n\t" or char.isprintable())


def _run(build: Build, *args: str) -> dict:
    env = cli.environment()
    if checkout := os.environ.get("BUILDCTL_LESSONS_CHECKOUT"):
        env["BUILDCTL_LESSONS_CHECKOUT"] = str(Path(checkout).expanduser().absolute())
    if role := os.environ.get("BUILDCTL_SUBPROCESS_ROLE"):
        env["BUILDCTL_SUBPROCESS_ROLE"] = role
    # Keep the CLI's per-project lookup for shared checkouts in a normal UI launch.
    if build.control_root != control_root_for(build.repo).resolve():
        env["BUILDCTL_STATE_DIR"] = str(build.control_root)
    message = "Could not get a lessons result from buildctl. Refresh Lessons before trying again."
    try:
        result = subprocess.run(
            build._command(["lessons", *args, "--json"]),
            cwd=cli.working_directory(build.repo), env=env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, encoding="utf-8", timeout=15,
        )
        data = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise Refused(message) from exc
    if isinstance(data, dict):
        reason = data.get("reason")
        if data.get("ok") is False and isinstance(reason, str) and reason:
            if reason.startswith("This draft changed or was already decided."):
                reason = "This draft changed or was already decided. Refresh Lessons and review it again."
            if reason.startswith("This suggestion changed or was already decided."):
                reason = "This suggestion changed or was already decided. Refresh Lessons and review it again."
            raise Refused(plain(reason))
        # The lesson list predates the ok field used by the other commands.
        if result.returncode == 0 and (data.get("ok") is True or (
                args == ("list",) and isinstance(data.get("lessons"), list))):
            return data
    raise Refused(message)


def _display(row: dict, field: str) -> dict:
    raw = row[field]
    try:
        lesson = parse_lesson(Path("lesson.md"), raw.encode(), practice_draft=bool(row.get("imported")))
    except LessonError:
        return {"title": row["id"], "body": plain(raw), "details": []}
    details = [
        f"Reviewer check: {lesson.check}",
        f"Languages: {', '.join(lesson.languages)}",
        f"Paths: {', '.join(lesson.paths)}",
        f"Roles: {', '.join(lesson.roles)}",
    ]
    details.extend(f"{item.project}, phase {item.phase}: {item.ref}" for item in lesson.evidence)
    return {"title": lesson.title, "body": plain(lesson.body.strip()), "details": details}


def _draft(row: dict) -> dict:
    evidence = []
    if row.get("imported"):
        evidence.append(f"Imported from {row['source_file']}, {row['source_section']}")
        if row.get("general_advice"):
            evidence.append("General engineering advice")
    for item in row.get("evidence", []):
        finding = item["finding"]
        claim = finding.get("claim") or finding.get("kind", "")
        evidence.append(f"Phase {item['phase']}, attempt {item['attempt']}: {claim}")
        if summary := item.get("handoff_summary"):
            evidence.append(f"Fix summary: {summary}")
    return {
        "id": row["id"], "nonce": row["nonce"], "markdown": row["draft"],
        "evidence": [plain(line) for line in evidence], "checkout": row.get("checkout"),
        **_display(row, "draft"),
    }


def view(build: Build) -> dict:
    drafts = _run(build, "drafts")
    pending = _run(build, "pending")
    lessons, lesson_message = _catalog(build, pending["pending"])
    suggestions, suggestion_message = _suggestions(build)
    return {
        "drafts": [_draft(row) for row in drafts["drafts"]],
        "pending": [_pending_row(row) for row in pending["pending"]],
        "apply_allowed": pending.get("apply_allowed") is True,
        "apply_reason": plain(pending.get("apply_reason") or ""),
        "answers": ANSWERS,
        "lessons": lessons, "lesson_message": lesson_message,
        "suggestions": suggestions, "suggestion_message": suggestion_message,
    }


def _pending_row(row: dict) -> dict:
    display = ({"title": "Retirement", "body": plain(row["retirement"]["reason"]), "details": []}
               if "retirement" in row else _display(row, "text"))
    return {"id": row["id"], "checkout": row.get("checkout"), **display}


def _catalog(build: Build, pending: list[dict]) -> tuple[list[dict], str]:
    try:
        data = _run(build, "list")
    except Refused as exc:
        return [], str(exc)
    queued = {row["id"] for row in pending if "retirement" in row}
    lessons = []
    for row in data["lessons"]:
        lesson_id = row["id"]
        measurement = row.get("measurement")
        details = [measurement_text(measurement)] if measurement is not None else []
        if lesson_id in queued:
            details.append("Retirement waiting to be applied.")
        elif row["status"] == "retired":
            details.append("Retired.")
        lessons.append({
            "id": lesson_id, "title": plain(row["title"]), "details": details,
            "can_retire": row["status"] == "active" and lesson_id not in queued,
        })
    return lessons, plain(data.get("measurement_unavailable") or "")


def _suggestions(build: Build) -> tuple[list[dict], str]:
    try:
        data = _run(build, "suggestions")
    except Refused as exc:
        return [], str(exc)
    suggestions = []
    for row in data["suggestions"]:
        evidence = []
        for item in row["evidence"]:
            finding = item["finding"]
            claim = finding["claim"] or finding["kind"]
            evidence.append(plain(f"{item['project']}, phase {item['phase']}, attempt {item['attempt']}: {claim}"))
        suggestions.append({key: row[key] for key in ("id", "nonce", "lesson_id", "title", "shared_id")}
                           | {"evidence": evidence})
    return suggestions, ""


def _operator_action(build: Build, action: str, body: dict) -> dict:
    lesson_id = body.get("id")
    if not isinstance(lesson_id, str) or not lesson_id or lesson_id.startswith("-") or "\0" in lesson_id:
        raise Refused("Choose a lesson or suggestion first.", 400)
    if action == "retire":
        reason = body.get("reason")
        if not isinstance(reason, str) or not reason.strip() or "\0" in reason:
            raise Refused("Enter a reason for retiring this lesson.", 400)
        result = _run(build, "retire", lesson_id, f"--reason={reason.strip()}")
        return {"message": f"Queued retirement of {result['lesson']} for apply."}
    nonce = body.get("nonce")
    if not isinstance(nonce, str) or not nonce or "\0" in nonce:
        raise Refused("Refresh Lessons and review the suggestion again.", 400)
    answer = "approve" if action == "suggestion-approve" else "decline"
    result = _run(build, "suggestions", "decide", lesson_id, answer, f"--nonce={nonce}")
    return {"message": (f"Wrote {result['lesson']} in the shared checkout. Review and commit it there."
                        if answer == "approve" else "Suggestion declined.")}


def act(build: Build, body: dict) -> dict:
    if not isinstance(body, dict):
        raise Refused("Choose a lesson action.", 400)
    answer = body.get("action")
    if answer in ("retire", "suggestion-approve", "suggestion-decline"):
        return _operator_action(build, answer, body)
    if answer == "apply":
        applied = _run(build, "apply")["applied"]
        message = (f"Applied {', '.join(applied)}. Commit the changes and pin the new lesson version."
                   if applied else "No lessons are waiting to be applied.")
        return {"message": message}
    if answer not in ("approve", "edit", "decline"):
        raise Refused("Choose how to decide this draft.", 400)
    draft, nonce, note = (body.get(key, "") for key in ("draft", "nonce", "note"))
    if not all(isinstance(value, str) and "\0" not in value for value in (draft, nonce, note)):
        raise Refused("The draft decision contains invalid text.", 400)
    if not draft or draft.startswith("-") or not nonce:
        raise Refused("Open a draft before recording a decision.", 400)
    args = ["decide", draft, "approve" if answer == "edit" else answer, f"--nonce={nonce}"]
    if note.strip():
        args.append(f"--note={note}")
    if answer == "edit":
        markdown = body.get("markdown")
        if not isinstance(markdown, str) or not markdown.strip():
            raise Refused("Enter the revised draft before approving it.", 400)
        try:
            with tempfile.TemporaryDirectory(prefix="buildctl-lesson-", dir=cli.working_directory(build.repo)) as folder:
                path = Path(folder) / "lesson.md"
                path.write_text(markdown, encoding="utf-8")
                result = _run(build, *args, "--edit", str(path))
        except (OSError, UnicodeError) as exc:
            raise Refused("Could not prepare the edited draft for buildctl.") from exc
    else:
        result = _run(build, *args)
    return {"message": f"Queued {result['lesson']} for apply." if answer != "decline" else "Draft declined."}
