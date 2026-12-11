"""Edit the shared lesson project list from the operator's checkout."""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .git import GitManager, GitSafetyError
from .history_fetch import fetch_address
from .lesson_files import LessonError
from .lesson_layout import PROJECTS_FILE, project_short_name, read_project_registry, shared_settings, validate_registry
from .phases import load_config
from .project_history import project_identity, project_remote


def add_project_commands(commands) -> None:
    projects = commands.add_parser("projects", help="manage the projects that share lessons")
    actions = projects.add_subparsers(dest="project_action", required=True)
    add = actions.add_parser("add", help="add this project to the shared list")
    add.add_argument("--fetch", help="fetch address to use in place of this project's Git remote")
    add.add_argument("--label", help="display name for this project")
    remove = actions.add_parser("remove", help="remove a project by short name")
    remove.add_argument("name")
    listing = actions.add_parser("list", help="list the projects that share lessons")
    for action in (add, remove, listing):
        action.add_argument("--checkout", metavar="PATH", help="shared lesson repository checkout")


def shared_checkout_path(root: Path, config: dict, explicit: str | None) -> Path:
    location = explicit if explicit is not None else os.environ.get("BUILDCTL_LESSONS_CHECKOUT")
    if location is None:
        pin = shared_settings(config, root)
        if pin is None:
            raise LessonError("Choose the shared lesson checkout with --checkout.")
        location = fetch_address(root, pin["source"])
        if not Path(location).is_absolute():
            raise LessonError("The shared lesson source is remote. Choose a local checkout with --checkout.")
    if not location.strip():
        raise LessonError("Choose the shared lesson checkout with --checkout.")
    checkout = Path(location).expanduser().resolve()
    if not checkout.is_dir():
        raise LessonError("The shared lesson checkout must be a Git working tree.")
    return checkout


def validate_checkout(checkout: Path) -> None:
    result = GitManager(checkout, {})._git("rev-parse", "--show-toplevel", check=False)
    if result.returncode or Path(result.stdout.rstrip("\n")).resolve() != checkout:
        raise LessonError("Choose the top folder of the shared lesson checkout.")


def shared_checkout(root: Path, config: dict, explicit: str | None) -> Path:
    checkout = shared_checkout_path(root, config, explicit)
    validate_checkout(checkout)
    return checkout


def registry_fetch(root: Path, address: str) -> str:
    try:
        if not address.strip():
            raise GitSafetyError("Empty address.")
        checked = fetch_address(root, address)
        if Path(checked).is_absolute():
            local = unquote(urlsplit(address).path) if "://" in address else address
            path = root / local
            if ".." in path.parts or any(part.is_symlink() for part in (path, *path.parents)):
                raise LessonError("Use a local fetch path without parent steps or symbolic links.")
        elif "://" in checked:
            parsed = urlsplit(checked)
            if parsed.scheme == "https":
                checked = parsed._replace(netloc=parsed.netloc.rsplit("@", 1)[-1], query="", fragment="").geturl()
            elif parsed.password is not None:
                raise LessonError("Use an SSH address with a login and no password.")
        return checked
    except (OSError, RuntimeError) as exc:
        raise LessonError("Use an HTTPS address, an SSH address or a safe local path for fetching.") from exc


def _project(root: Path, config: dict, args) -> dict:
    git = GitManager(root, config)
    try:
        remote = project_remote(git)
        project_id, _ = project_identity(git, address=remote)
    except (GitSafetyError, ValueError) as exc:
        raise LessonError("Could not read this project's history identity. Check its Git remote and commits.") from exc
    name = project_short_name(config, project_id)
    label = name if args.label is None else args.label
    if not label.strip() or not label.isprintable():
        raise LessonError("Use a project label with printable text.")
    address = args.fetch if args.fetch is not None else remote or str(root)
    return {"id": project_id, "name": name, "fetch": registry_fetch(root, address), "label": label}


def _write_registry(checkout: Path, records: list[dict]) -> None:
    validate_registry(checkout / PROJECTS_FILE, records)
    records = [{**record, "fetch": registry_fetch(checkout, record["fetch"])} for record in records]
    with tempfile.TemporaryDirectory(prefix=".buildctl-projects-", dir=checkout) as temporary:
        staged = Path(temporary) / PROJECTS_FILE
        staged.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
        staged.replace(checkout / PROJECTS_FILE)


@contextmanager
def checkout_lock(checkout: Path):
    # Use the directory so the lock survives file replacements.
    fd = os.open(checkout, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def projects_command(args, root: Path) -> int:
    action = args.project_action
    if action != "list" and (os.environ.get("BUILDCTL_SUBPROCESS_ROLE")
                             or os.environ.get("BUILDCTL_GATE_PROCESS") == "1"):
        raise LessonError("Only an operator can change the shared project list.")
    path = root / "build.yaml"
    config = load_config(path) if path.is_file() else {}
    checkout = shared_checkout(root, config, args.checkout)
    if action == "list":
        records = read_project_registry(checkout)
        print("Projects that share lessons:" if records else "No projects share lessons yet.")
        for record in records:
            label = "".join(char for char in record["label"] if char.isprintable())
            print(f"  {record['name']}  {label}")
        return 0

    if args.dry_run:
        print("Dry run. The shared project list was left unchanged.")
        return 0
    record = _project(root, config, args) if action == "add" else None
    with checkout_lock(checkout):
        records = list(read_project_registry(checkout))
        if record is not None:
            records.append(record)
        else:
            remaining = [entry for entry in records if entry["name"] != args.name]
            if len(remaining) == len(records):
                raise LessonError("No project has that short name. Run buildctl lessons projects list.")
            records = remaining
        _write_registry(checkout, records)
    if record is not None:
        print(f"Added {record['name']} to the shared project list.")
    else:
        print(f"Removed {args.name} from the shared project list.")
    return 0
