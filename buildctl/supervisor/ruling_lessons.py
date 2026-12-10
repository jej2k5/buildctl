"""Queue project lessons from recorded operator rulings."""
from datetime import datetime, timezone
from pathlib import Path

from .lesson_approval import DEFAULT_ROLES
from .lesson_files import Evidence, LessonError, new_lesson
from .lesson_pending import PendingLessons
from .lesson_scope import project_languages
from .project_history import history_text, project_identity
from .safety import ensure_safe_relative, redact


def queue(supervisor, state, decision, answer: str, note: str, findings: list[dict]) -> None:
    root = supervisor.root.resolve()
    if supervisor.control_root.resolve().is_relative_to(root):
        raise LessonError("Choose a buildctl control folder outside the project.")
    workspace = Path(state.workspace) if state.workspace else root
    paths = tuple(sorted({_finding_path(root, workspace, item["path"]) for item in findings}))
    if not paths:
        raise LessonError("The ruling has no finding paths.")
    project, secrets = project_identity(supervisor.git)
    secrets.extend(supervisor._history_credentials())
    note = redact(note, secrets, limit=len(note)).strip()
    positions = state.phase_history.get("debates", {}).get(str(decision.debate), {})
    context = f"Attempt {decision.phase_attempt}, debate {decision.debate}"
    evidence = [Evidence(project, decision.phase, "operator-ruling", f"{context}. Answer {answer}.")]
    for kind, value in [
        ("operator-note", note),
        ("implementer-position", positions.get("implementer")),
        ("reviewer-position", positions.get("reviewer")),
        *(("finding-claim", item.get("claim")) for item in findings),
    ]:
        cleaned = history_text(value, secrets)
        if cleaned:
            evidence.append(Evidence(project, decision.phase, kind, " ".join(cleaned.split())))

    pending = PendingLessons(supervisor.control_root)
    journal = pending.read()
    lesson_id = pending.project_id(root, journal) if note else "L-0"
    one_line = " ".join(note.split())
    title = one_line if 20 <= len(one_line) <= 100 else f"Debate ruling for phase {decision.phase}"
    body = f"The operator chose `{answer}`."
    if note:
        body += f"\n\n{note}"
    lesson = new_lesson(
        Path(f"{lesson_id}.md"), id=lesson_id, title=title, kind="lesson", status="active",
        decided=datetime.now(timezone.utc).date().isoformat(),
        check=one_line or "Check that the work follows the operator's ruling.",
        languages=tuple(sorted(project_languages(workspace))) or ("any",),
        paths=paths, roles=DEFAULT_ROLES, body=body, evidence=tuple(evidence),
    )
    if note:
        pending.add(journal, lesson, source="ruling", note=note)
    else:
        pending.store.add_requests({
            f"ruling-{decision.nonce}": {
                "signatures": [], "project_id": project, "draft_status": "drafted", "evidence": [],
                "draft": lesson.raw.decode("utf-8"),
            }
        })


def _finding_path(root: Path, workspace: Path, path: str) -> str:
    relative = Path(path)
    if (not relative.parts or relative.as_posix() != path or path == "any"
            or ".git" in relative.parts or any(char in path for char in "*?[]\\")
            or any(not char.isprintable() for char in path)):
        raise LessonError("A finding path cannot be used as an exact lesson path.")
    ensure_safe_relative(root, path)
    ensure_safe_relative(workspace, path)
    return path
