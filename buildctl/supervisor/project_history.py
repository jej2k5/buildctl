"""Allowlisted phase records stored outside the working tree."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from .. import __version__
from .evidence import CONTROL, EvidenceBranch, canonical, scrub
from .history_fetch import HISTORY_PREFIX, HISTORY_REMOTE_PREFIX, fetch_history
from .lesson_delivery import lesson_citation
from .lesson_files import LESSON_ID
from .state import now

TEXT_LIMIT = 1500
ENTRY_PATH = re.compile(r"phase-(0|[1-9][0-9]*)/attempt-([1-9][0-9]*)(?:-[a-f0-9]{64})?\.json")
FENCE = re.compile(r"^\s*(?:>\s*)*(?:[-*+]\s+)?(`{3,}|~{3,})")
DIFF = re.compile(r"^\s*(?:diff |index |(?:old|new) mode |(?:new|deleted) file mode |"
                  r"(?:rename|copy) (?:from|to) |(?:dis)?similarity index |Binary files |"
                  r"GIT binary patch|@@|--- |\+\+\+ )")
DIFF_CHANGE = re.compile(r"^\s*[+-](?!\s+\S)")
PROMPT_BOUNDARY = re.compile(r"UNTRUSTED_DATA|TRUSTED SUPERVISOR INSTRUCTIONS|PINNED OUTPUT CONTRACT")


def history_text(value, secret_values=(), limit=TEXT_LIMIT) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned, _ = scrub(value, list(secret_values))
    if PROMPT_BOUNDARY.search(cleaned):
        return None
    lines = []
    fence = None
    in_diff = False
    for line in cleaned.splitlines():
        match = FENCE.match(line)
        if fence:
            if match and match[1].startswith(fence) and not line[match.end():].strip():
                fence = None
            continue
        if match:
            fence = match[1]
            continue
        unquoted = re.sub(r"^(?: *> ?)+", "", line)
        if DIFF.match(unquoted):
            in_diff = True
            continue
        if DIFF_CHANGE.match(unquoted):
            continue
        if in_diff and unquoted.startswith((" ", "+", "-", r"\ No newline at end of file")):
            continue
        in_diff = False
        if re.match(r"^(?: {4}| *	)", unquoted):
            continue
        lines.append(re.sub(r"`+[^`]*`+", "", CONTROL.sub("", line)))
    cleaned, _ = scrub("\n".join(lines).strip(), list(secret_values))
    cleaned, _ = scrub(cleaned[:limit], list(secret_values))
    return cleaned[:limit]


def history_error_detail(error: Exception, secret_values=()) -> str:
    detail = re.sub(r"(://)[^\s/]+@", r"\1[REDACTED]@", str(error))
    return history_text(detail, secret_values, limit=500) or type(error).__name__


def normalized_remote(address: str) -> tuple[str, list[str]]:
    """Remove transport, credentials, query and fragment from a Git address."""
    credentials = []
    scp = re.fullmatch(r"(?:(?P<user>[^@/]+)@)?(?P<host>\[[^\]]+\]|[^:/]+):(?P<path>.+)", address)
    if "://" in address:
        parsed = urlsplit(address)
        credentials = [item for item in (parsed.username, parsed.password) if item]
        host = parsed.netloc.rsplit("@", 1)[-1]
        path = host + "/" + parsed.path.lstrip("/") if host else parsed.path
    elif scp:
        credentials = [scp["user"]] if scp["user"] else []
        path = f"{scp['host']}/{scp['path'].lstrip('/')}"
    else:
        path = address
    normalized = path.split("?", 1)[0].split("#", 1)[0].rstrip("/").lower().removesuffix(".git")
    return normalized, sorted({item for value in credentials for item in (value, unquote(value))},
                              key=lambda item: (-len(item), item))


def project_remote(git) -> str | None:
    preferred = git.config.get("git", {}).get("remote", "origin")
    remotes = git._git("remote").stdout.splitlines()
    if remotes:
        remote = preferred if preferred in remotes else remotes[0]
        return git._git("remote", "get-url", "--", remote).stdout.removesuffix("\n")
    return None


def project_identity(git, *, address: str | None = None) -> tuple[str, list[str]]:
    if address is None:
        address = project_remote(git)
    if address is not None:
        if address.lower().startswith("file://"):
            parsed = urlsplit(address)
            local = Path(unquote(parsed.path))
        elif "://" not in address and (address.startswith(("/", "./", "../")) or ":" not in address):
            local = git.root / address
        else:
            return normalized_remote(address)
        digest = hashlib.sha256(os.fsencode(local.resolve())).hexdigest()
        return f"local:{digest}", []
    return min(git._git("rev-list", "--first-parent", "--max-parents=0", "HEAD").stdout.split()), []


def machine_identity(state_home: Path) -> str:
    state_home.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = state_home / "machine-id"
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=state_home, mode="w") as source:
            source.write(secrets.token_hex(16) + "\n")
            source.flush()
            try:
                os.link(source.name, target)
            except FileExistsError:
                pass
    identity = target.read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{32}", identity):
        raise ValueError("The buildctl machine id must contain 32 lowercase hex digits.")
    return identity


def capture_findings(attempt: dict, report: dict, *, after_fix_round: bool | None = None) -> None:
    findings = attempt.setdefault("findings", [])
    if after_fix_round is not None:
        attempt.setdefault("after_fix_round", after_fix_round)
    for item in report.get("findings", []):
        finding = {key: item.get(key) for key in ("claim_key", "kind", "path", "line", "claim", "rationale")}
        finding["verdict"] = (item["status"] if item["status"] in {"resolved", "dismissed"}
                              else report["verdict"])
        prior = next((row for row in reversed(findings)
                      if (row["claim_key"], row["path"]) == (finding["claim_key"], finding["path"])), None)
        if prior is None or any(prior[key] != value for key, value in finding.items()):
            record = {**finding, "paid_fix_round": False}
            if "after_fix_round" in attempt:
                record["after_fix_round"] = attempt["after_fix_round"]
            findings.append(record)


def mark_fix_round(attempt: dict) -> None:
    # Gate failures can send work back before the first review.
    if "after_fix_round" in attempt:
        attempt["after_fix_round"] = True
    for finding in attempt.get("findings", []):
        finding["paid_fix_round"] = True


def capture_dismissals(attempt: dict, result: dict, findings) -> None:
    if result.get("status") != "agreement":
        return
    dropped = {item["finding_id"] for item in result["finding_dispositions"]
               if isinstance(item, dict) and isinstance(item.get("finding_id"), str)
               and item.get("disposition") == "dropped"}
    identities = {(item.get("claim_key"), item.get("path")) for item in findings
                  if item.get("id") in dropped}
    for finding in attempt.get("findings", []):
        if (finding.get("claim_key"), finding.get("path")) in identities:
            finding["overruled"] = True


def capture_debate(attempt: dict, number: int, **fields: Any) -> None:
    attempt.setdefault("debates", {}).setdefault(str(number), {}).update(fields)


def make_entry(project: str, machine: str, label: str | None, phase: int, attempt: int,
               data: dict, stop: dict | None, secret_values=(), *, ended_at: str | None = None,
               calls: Iterable[dict] = ()) -> dict:
    def clean(value):
        return history_text(value, secret_values)

    def clean_id(value):
        return value if isinstance(value, str) and LESSON_ID.fullmatch(value) and clean(value) == value else None

    findings = [
        {**{key: clean(item.get(key)) for key in ("claim_key", "kind", "path", "claim", "rationale", "verdict")},
         "line": item["line"] if type(item.get("line")) is int else None,
         "lesson_id": clean_id(lesson_citation(item.get("rationale"))),
         "paid_fix_round": item["paid_fix_round"],
         **{key: item[key] for key in ("after_fix_round", "overruled") if key in item}}
        for item in data.get("findings", [])
    ]
    debates = [
        {"number": int(number), **{key: clean(item.get(key)) for key in
         ("result", "implementer", "reviewer", "operator_answer", "operator_note")}}
        for number, item in sorted(data.get("debates", {}).items(), key=lambda pair: int(pair[0]))
    ]
    return {
        "project_id": history_text(project), "machine_id": history_text(machine),
        "machine_label": history_text(label, secret_values, limit=80),
        "phase": phase, "attempt": attempt, "findings": findings, "debates": debates,
        "lesson_calls": [
            {"operation": clean(call["operation"]), "role": call["role"],
             "lesson_ids": [value for value in call["lesson_ids"] if clean_id(value)]}
            for call in calls
        ],
        "handoff_summary": clean(data.get("summary")),
        "stop_code": clean(stop["code"]) if stop else None,
        "stop_reason": clean(stop["meaning"]) if stop else None,
        "started_at": clean(data.get("started_at")), "ended_at": clean(ended_at or now()),
        "buildctl_version": clean(__version__),
    }


def next_attempt_fix(entry: dict, following: dict, finding: dict) -> str | None:
    """Use the next attempt's explicit resolution and its own summary."""
    if any(entry[key] != following[key] for key in ("project_id", "machine_id", "phase")):
        return None
    if following["attempt"] != entry["attempt"] + 1:
        return None
    matching = [item for item in following["findings"]
                if (item["claim_key"], item["path"]) == (finding["claim_key"], finding["path"])]
    if matching and matching[-1]["verdict"] == "resolved":
        return following["handoff_summary"]
    return None


class HistoryRef(EvidenceBranch):
    """Use an isolated index and a compare-and-swap update, as receipts do."""

    def __init__(self, root, runner, machine):
        if not re.fullmatch(r"[a-f0-9]{32}", machine):
            raise ValueError("Invalid buildctl machine id.")
        super().__init__(root, runner, HISTORY_PREFIX + machine)

    def sync(self, remote: str) -> None:
        address = self._git("remote", "get-url", "--", remote).stdout.removesuffix("\n")
        fetch_history(self.root, address, self.runner)
        tracking = self.ref.replace(HISTORY_PREFIX, HISTORY_REMOTE_PREFIX, 1)
        remote_head = EvidenceBranch(self.root, self.runner, tracking).head()
        if remote_head is None:
            return
        local_head = self.head()
        if local_head is None or self._git("merge-base", "--is-ancestor", local_head, remote_head,
                                           check=False).returncode == 0:
            self.install(local_head, remote_head)
        elif self._git("merge-base", "--is-ancestor", remote_head, local_head,
                       check=False).returncode == 1:
            self.install(local_head, self._merge_entries(local_head, remote_head))

    def _entry_blobs(self, head: str) -> dict[str, str]:
        entries = {}
        tree = self._git("ls-tree", "-r", "-z", head)
        for row in tree.stdout.rstrip("\0").split("\0") if tree.stdout else ():
            metadata, path = row.split("\t", 1)
            mode, kind, blob = metadata.split()
            if mode == "100644" and kind == "blob" and ENTRY_PATH.fullmatch(path):
                entries[path] = blob
        return entries

    def _merge_entries(self, local: str, remote: str) -> str:
        entries = self._entry_blobs(local)
        with tempfile.TemporaryDirectory() as directory:
            env = {"GIT_INDEX_FILE": str(Path(directory) / "index")}
            self._git("read-tree", local, env=env)
            for path, blob in self._entry_blobs(remote).items():
                if path in entries and entries[path] != blob:
                    phase, attempt = ENTRY_PATH.fullmatch(path).groups()
                    suffix = hashlib.sha256(blob.encode("ascii")).hexdigest()
                    path = f"phase-{phase}/attempt-{attempt}-{suffix}.json"
                if path not in entries:
                    self._git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
                    entries[path] = blob
            tree = self._git("write-tree", env=env).stdout.strip()
            return self._git("commit-tree", tree, "-p", local, "-p", remote,
                             "-m", "Combine build history").stdout.strip()

    def push(self, remote: str) -> None:
        self._git("push", "--", remote, f"{self.ref}:{self.ref}")

    def prepare(self, entry: dict, scratch: Path) -> tuple[str | None, str]:
        parent = self.head()
        phase, attempt = entry["phase"], entry["attempt"]
        path = f"phase-{phase}/attempt-{attempt}.json"
        if parent:
            existing = self._git("cat-file", "blob", f"{parent}:{path}", check=False)
            if existing.returncode == 0:
                started = entry["started_at"]
                if json.loads(existing.stdout)["started_at"] == started:
                    return parent, parent
                # Independent clones can start the same numbered attempt on one machine.
                suffix = hashlib.sha256(canonical(started)).hexdigest()
                path = f"phase-{phase}/attempt-{attempt}-{suffix}.json"
                if self._git("cat-file", "-e", f"{parent}:{path}", check=False).returncode == 0:
                    return parent, parent
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as directory:
            source = Path(directory) / "entry.json"
            source.write_bytes(canonical(entry))
            blob = self._git("hash-object", "-w", "--no-filters", str(source)).stdout.strip()
            env = {"GIT_INDEX_FILE": str(Path(directory) / "index")}
            if parent:
                self._git("read-tree", parent, env=env)
            self._git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
            tree = self._git("write-tree", env=env).stdout.strip()
            commit = self._git("-c", "user.name=buildctl", "-c", "user.email=buildctl@localhost",
                               "commit-tree", tree, *(("-p", parent) if parent else ()),
                               "-m", f"History for phase {phase}, attempt {attempt}").stdout.strip()
        return parent, commit

    def install(self, parent: str | None, commit: str) -> None:
        if commit != parent:
            self._git("update-ref", self.ref, commit, parent or "0" * len(commit))

    def append(self, entry: dict, scratch: Path) -> bool:
        parent, commit = self.prepare(entry, scratch)
        self.install(parent, commit)
        return commit != parent
