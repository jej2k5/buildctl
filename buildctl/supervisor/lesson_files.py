"""Read and write the fixed lesson front matter."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

SHORT_NAME = r"[a-z0-9][a-z0-9-]*"
LOCAL_ID = r"L-[0-9]+"
SHARED_ID = rf"S-{SHORT_NAME}-[0-9]+"
LESSON_ID = re.compile(rf"(?:{LOCAL_ID}|{SHARED_ID})")
ROLE = re.compile(rf"(?:discover|implementer|reviewer|specialist:{SHORT_NAME})")
REQUIRED = ("id", "title", "kind", "status", "applies_to", "decided", "check")
SCOPE = ("languages", "paths", "roles")
EVIDENCE = ("project", "phase", "kind", "ref")
LINE = re.compile(r"(  - |    |  )?([a-z][a-z_]*):(?: (.*))?")
TOKEN = re.compile(r'\s*("(?:[^"\\]|\\.)*"|[^",\[\]{}]+?)\s*(,|$)')


class LessonError(ValueError):
    pass


@dataclass(frozen=True)
class Evidence:
    project: str
    phase: int
    kind: str
    ref: str


@dataclass(frozen=True)
class Lesson:
    id: str
    title: str
    kind: str
    status: str
    decided: str
    check: str
    languages: tuple[str, ...]
    paths: tuple[str, ...]
    roles: tuple[str, ...]
    evidence: tuple[Evidence, ...]
    decided_by: str | None
    body: str
    raw: bytes


def _fail(path: Path, line: int, message: str) -> LessonError:
    return LessonError(f"{path}:{line}: {message}")


def _scalar(value: str, path: Path, line: int, field: str) -> str:
    if value.startswith('"'):
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise _fail(path, line, f"invalid quoted value for {field}") from exc
    elif (not value or value[0] in "'[{&*!>|%@`#"
          or re.match(r"-(?: |$)", value) or " #" in value or ": " in value or value.endswith(":")):
        raise _fail(path, line, f"invalid value for {field}; quote text with double quotes")
    if (not isinstance(value, str) or not value.strip()
            or any(ord(c) < 32 or 0x7f <= ord(c) <= 0x9f or 0xd800 <= ord(c) <= 0xdfff for c in value)):
        raise _fail(path, line, f"{field} must be nonempty text on one line")
    return value


def _list(value: str, path: Path, line: int, field: str) -> tuple[str, ...]:
    if not (value.startswith("[") and value.endswith("]")):
        raise _fail(path, line, f"{field} must be a bracketed list")
    rest = value[1:-1]
    result = []
    while rest:
        item = TOKEN.match(rest)
        if not item:
            raise _fail(path, line, f"invalid list for {field}")
        result.append(_scalar(item[1], path, line, field))
        rest = rest[item.end():]
        if item[2] and not rest.strip():
            raise _fail(path, line, f"trailing comma in {field}")
    if not result:
        raise _fail(path, line, f"{field} must name at least one value")
    return tuple(result)


def parse_lesson(path: Path, raw: bytes, *, practice_draft: bool = False) -> Lesson:
    try:
        lines = raw.decode("utf-8").split("\n")
    except UnicodeDecodeError as exc:
        raise _fail(path, raw[:exc.start].count(b"\n") + 1, "expected UTF-8") from exc
    if lines[0].removesuffix("\r") != "---":
        raise _fail(path, 1, "expected opening ---")
    top = {}
    scope = {}
    evidence = []
    section = None
    for line, content in enumerate(lines[1:], 2):
        content = content.removesuffix("\r")
        if content == "---":
            break
        match = LINE.fullmatch(content)
        if not match:
            raise _fail(path, line, "line outside the front matter subset")
        indent, key, value = match.groups()
        if indent is None:
            target, allowed = top, (*REQUIRED, "evidence", "decided_by")
            section = key
        elif section == "applies_to" and indent == "  ":
            target, allowed = scope, SCOPE
        elif section == "evidence" and top["evidence"][0] is None and indent == "  - ":
            target, allowed = {}, EVIDENCE
            evidence.append(target)
        elif section == "evidence" and indent == "    " and evidence and top["evidence"][0] is None:
            target, allowed = evidence[-1], EVIDENCE
        else:
            raise _fail(path, line, f"unexpected field {key} in front matter")
        if key not in allowed:
            raise _fail(path, line, f"unknown field {key}")
        if key in target:
            raise _fail(path, line, f"duplicate field {key}")
        if target is scope:
            parsed = _list(value or "", path, line, key)
        elif target is top and key == "applies_to" and value is None:
            parsed = None
        elif target is top and key == "evidence" and value in (None, "[]"):
            parsed = value
        else:
            parsed = _scalar(value or "", path, line, key)
        target[key] = parsed, line
    else:
        raise _fail(path, len(lines), "expected closing ---")
    body = "\n".join(lines[line:])
    if not body.strip():
        raise _fail(path, line + 1, "missing lesson body")
    return _validate(path, top, scope, evidence, body, raw, practice_draft)


def _validate(path, top, scope, evidence, body, raw, practice_draft) -> Lesson:
    def required(fields, key, fallback=1):
        if key not in fields:
            raise _fail(path, fallback, f"missing required field {key}")
        return fields[key][0]

    values = {key: required(top, key) for key in REQUIRED}
    applies_line = top["applies_to"][1]
    if values.pop("applies_to") is not None:
        raise _fail(path, applies_line, "applies_to must contain languages, paths and roles")
    values.update({key: required(scope, key, applies_line) for key in SCOPE})
    for key, valid, expected in (
        ("id", LESSON_ID.fullmatch(values["id"]), "a project or shared lesson id"),
        ("kind", values["kind"] in ("lesson", "practice"), "lesson or practice"),
        ("status", values["status"] in ("active", "retired"), "active or retired"),
    ):
        if not valid:
            raise _fail(path, top[key][1], f"{key} must be {expected}")
    try:
        if date.fromisoformat(values["decided"]).isoformat() != values["decided"]:
            raise ValueError
    except ValueError as exc:
        raise _fail(path, top["decided"][1], "decided must be a date in YYYY-MM-DD form") from exc
    for role in values["roles"]:
        if not ROLE.fullmatch(role):
            raise _fail(path, scope["roles"][1], f"unknown role {role}")
    for language in values["languages"]:
        if not re.fullmatch(SHORT_NAME, language):
            raise _fail(path, scope["languages"][1], f"invalid language {language}")
    values["decided_by"] = top.get("decided_by", (None, 1))[0]
    if practice_draft:
        if values["kind"] != "practice":
            raise _fail(path, top["kind"][1], "expected a practice draft")
        if "decided_by" in top:
            raise _fail(path, top["decided_by"][1], "only the operator can decide a practice")
    if values["kind"] == "practice":
        if not practice_draft:
            required(top, "decided_by")
        if "evidence" in top:
            raise _fail(path, top["evidence"][1], "a practice uses decided_by instead of evidence")
    else:
        required(top, "evidence")
        if not evidence:
            raise _fail(path, top["evidence"][1], "evidence must contain at least one item")
        if "decided_by" in top:
            raise _fail(path, top["decided_by"][1], "decided_by is a practice field")
    records = []
    for item in evidence:
        start = next(iter(item.values()))[1]
        project, phase, kind, ref = (required(item, key, start) for key in EVIDENCE)
        if not re.fullmatch(r"[0-9]+", phase):
            raise _fail(path, item["phase"][1], "evidence phase must be a nonnegative phase number")
        try:
            number = int(phase)
        except ValueError as exc:
            raise _fail(path, item["phase"][1], "evidence phase number is too long") from exc
        records.append(Evidence(project, number, kind, ref))
    return Lesson(**values, evidence=tuple(records), body=body, raw=raw)


def read_lesson(path: Path) -> Lesson:
    try:
        return parse_lesson(path, path.read_bytes())
    except OSError as exc:
        raise LessonError(f"{path}: cannot read lesson: {exc.strerror}") from exc


def write_lesson(path: Path, lesson: Lesson) -> None:
    """Write the validated bytes of a parsed or newly built lesson."""
    if path.name != f"{lesson.id}.md" or lesson != parse_lesson(path, lesson.raw):
        raise LessonError(f"{path}: lesson content must match its fields and filename")
    with path.open("xb") as stream:
        stream.write(lesson.raw)


def new_lesson(path: Path, *, id: str, title: str, kind: str, status: str,
               decided: str, check: str, languages: tuple[str, ...], paths: tuple[str, ...],
               roles: tuple[str, ...], body: str, evidence: tuple[Evidence, ...] = (),
               decided_by: str | None = None) -> Lesson:
    """Build a lesson using the file reader's checks."""
    fields = {"id": id, "title": title, "kind": kind, "status": status, "decided": decided, "check": check}
    lines = ["---", *(f"{key}: {json.dumps(value)}" for key, value in fields.items()), "applies_to:"]
    for key, value in zip(SCOPE, (languages, paths, roles)):
        lines.append(f"  {key}: {json.dumps(value)}")
    if decided_by is not None:
        lines.append(f"decided_by: {json.dumps(decided_by)}")
    if evidence:
        lines.append("evidence:")
        for item in evidence:
            lines.append(f"  - project: {json.dumps(item.project)}")
            lines.append(f"    phase: {item.phase}")
            lines.append(f"    kind: {json.dumps(item.kind)}")
            lines.append(f"    ref: {json.dumps(item.ref)}")
    lines.extend(("---", body))
    return parse_lesson(path, "\n".join(lines).encode())
