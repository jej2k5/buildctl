"""Read the entries for one project across its local and fetched references."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone

from .evidence import EvidenceBranch
from .git import GitSafetyError
from .history_fetch import HISTORY_PREFIX, HISTORY_REMOTE_PREFIX, fetch_history
from .project_history import ENTRY_PATH, history_text, project_identity, project_remote


def read_project_history(git, *, allow_stale: bool = False) -> tuple[str, list[str], list[dict]]:
    address = project_remote(git)
    if address is not None:
        try:
            fetch_history(git.root, address, git.runner)
        except GitSafetyError:
            if not allow_stale:
                raise
            print("Could not fetch remote history. Other machines' entries may be out of date.",
                  file=sys.stderr)
    project, credentials = project_identity(git, address=address)
    project = history_text(project)
    reader = EvidenceBranch(git.root, git.runner)
    refs = reader._git("for-each-ref", "--format=%(refname) %(objectname)",
                       HISTORY_PREFIX, HISTORY_REMOTE_PREFIX).stdout.splitlines()
    entries = []
    seen_tips = set()
    seen_blobs = set()
    for row in refs:
        ref, tip = row.split()
        machine = ref.rsplit("/", 1)[-1]
        if ref not in {HISTORY_PREFIX + machine, HISTORY_REMOTE_PREFIX + machine}:
            continue
        if not re.fullmatch(r"[a-f0-9]{32}", machine) or (machine, tip) in seen_tips:
            continue
        seen_tips.add((machine, tip))
        tree = reader._git("ls-tree", "-r", tip, check=False)
        for line in tree.stdout.splitlines():
            metadata, path = line.split("\t", 1)
            mode, kind, blob = metadata.split()
            match = ENTRY_PATH.fullmatch(path)
            if not match or mode != "100644" or kind != "blob" or blob in seen_blobs:
                continue
            phase, attempt = map(int, match.groups())
            try:
                entry = json.loads(reader._git("cat-file", "blob", blob).stdout)
            except (ValueError, RecursionError):
                continue
            if (isinstance(entry, dict) and entry.get("project_id") == project
                    and entry.get("machine_id") == machine and type(entry.get("phase")) is int
                    and type(entry.get("attempt")) is int and entry["phase"] == phase
                    and entry["attempt"] == attempt):
                seen_blobs.add(blob)
                entries.append(entry)
    return project, credentials, entries


def history_date(value) -> datetime:
    try:
        date = datetime.fromisoformat(value)
        return date.astimezone(timezone.utc) if date.tzinfo else date.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return datetime.min.replace(tzinfo=timezone.utc)


def show_history(git) -> None:
    project, credentials, entries = read_project_history(git, allow_stale=True)
    print(f"Project {project}")
    if not entries:
        print("No build history found.")
        return
    machines: dict[str, list[dict]] = {}
    for entry in entries:
        machines.setdefault(entry["machine_id"], []).append(entry)
    for machine, records in sorted(machines.items()):
        newest = max(history_date(item.get("ended_at")) for item in records)
        date = newest.isoformat() if newest.year > 1 else "unknown date"
        labels = {label.replace("\n", " ") for item in records
                  if (label := history_text(item.get("machine_label"), credentials, limit=80))}
        label = f" ({', '.join(sorted(labels))})" if labels else ""
        phases = ", ".join(str(phase) for phase in sorted({item["phase"] for item in records}))
        print(f"  {machine}{label} | Phases {phases} | Newest {date}")
