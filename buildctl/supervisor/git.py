from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import pairwise
from pathlib import Path
from typing import Any, Callable

from .safety import (UnsafeCleanup, ensure_safe_relative, matches_secret_pattern, purge_ephemeral_artifacts,
                     secret_shaped)
from .evidence import EVIDENCE_BRANCH, recording_enabled
from .governance import governance_documents, is_governance_path
from .review import REBUILT_COVERAGE_DISPOSITION


class GitSafetyError(RuntimeError):
    pass


DEFAULT_INTEGRATION_BRANCH = "main"


@dataclass(frozen=True)
class Delta:
    added_or_modified: tuple[str, ...]
    deleted: tuple[str, ...]
    changes: tuple[dict[str, Any], ...]
    digest: str


class GitManager:
    def __init__(self, root: Path, config: dict[str, Any], runner: Callable[..., Any] = subprocess.run):
        self.root, self.config, self.runner = root.resolve(), config, runner

    def _git(self, *args: str, cwd: Path | None = None, check: bool = True,
             text: bool = True) -> Any:
        env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL") if key in os.environ}
        env.update({"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"})
        result = self.runner(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=cwd or self.root,
                             text=text, capture_output=True, env=env)
        if check and result.returncode:
            raise GitSafetyError(os.fsdecode(result.stderr).strip() or f"git {' '.join(args)} failed")
        return result

    def current_sha(self) -> str:
        return self._git("rev-parse", "HEAD").stdout.strip()

    def tree_hash(self) -> str:
        return self._git("rev-parse", "HEAD^{tree}").stdout.strip()

    def ensure_safe(self, expected_sha: str | None = None) -> None:
        if self._git("rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
            raise GitSafetyError("not inside a Git worktree")
        if expected_sha and self.current_sha() != expected_sha:
            raise GitSafetyError("authoritative repository moved from pinned base SHA")
        if self._git("status", "--porcelain=v1", "--untracked-files=all").stdout.strip():
            raise GitSafetyError("uncommitted user work detected; authoritative repository is untouched")

    def create_isolated_clone(self, base_sha: str, destination: Path) -> Path:
        destination = destination.resolve()
        self.ensure_safe(base_sha)
        if destination.exists():
            raise GitSafetyError("phase clone already exists; reconcile it instead of recreating")
        destination.parent.mkdir(parents=True, exist_ok=True)
        # `ensure_safe` just proved the base is HEAD, so one branch is enough, and receipts stay out
        # of the workspace. Defensive only: receipts are built to be shared.
        narrow = ["--single-branch"] if recording_enabled(self.config) else []
        completed = self.runner(["git", "clone", "--no-local", "--no-hardlinks", "--no-checkout", *narrow,
                                 str(self.root), str(destination)], text=True, capture_output=True,
                                env={"PATH": os.environ.get("PATH", "")})
        if completed.returncode:
            raise GitSafetyError(f"isolated clone failed: {completed.stderr.strip()}")
        self._git("checkout", "--detach", base_sha, cwd=destination)
        self._git("remote", "remove", "origin", cwd=destination)
        if self._git("remote", cwd=destination).stdout.strip():
            raise GitSafetyError("agent clone retains a remote")
        return destination

    def prepare_agent_workspace(self, workspace: Path) -> None:
        """Remove ambient project instruction sources before the agent process starts."""
        for relative in ("AGENTS.md", "CLAUDE.md", ".claude", ".codex", ".agents"):
            target = workspace.resolve() / relative
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            elif target.exists() or target.is_symlink():
                target.unlink()

    def manifest(self, workspace: Path) -> dict[str, str]:
        result: dict[str, str] = {}
        for path in sorted(workspace.rglob("*")):
            parts = path.relative_to(workspace).parts
            if ".git" in parts or ".factory-runtime" in parts or (path.is_dir() and not path.is_symlink()):
                continue
            relative = path.relative_to(workspace).as_posix()
            if path.is_symlink():
                result[relative] = "SYMLINK:" + os.readlink(path)
            else:
                info = path.stat()
                if not stat.S_ISREG(info.st_mode):
                    raise GitSafetyError(f"not a regular phase file: {relative}")
                result[relative] = file_entry(path.read_bytes(), info.st_mode)
        return result

    def base_modes(self, base_sha: str) -> dict[str, str]:
        entries = self._git("ls-tree", "-rz", base_sha, text=False).stdout
        modes = {}
        for entry in entries.split(b"\0"):
            if entry:
                metadata, path = entry.split(b"\t", 1)
                modes[os.fsdecode(path)] = metadata.split()[0].decode()
        return modes

    def baseline_modes(self, baseline: dict[str, str], base_sha: str) -> dict[str, str]:
        # Older attempts recorded only bytes. Recover modes from the pinned commit.
        if all(":" in entry for entry in baseline.values()):
            return baseline
        modes = self.base_modes(base_sha)
        return {path: entry if ":" in entry else f"{modes.get(path, '100644')}:{entry}"
                for path, entry in baseline.items()}

    def attributed_delta(self, workspace: Path, before: dict[str, str], allowed_paths: tuple[str, ...],
                         *, base_sha: str | None = None) -> Delta:
        # Defence in depth behind the suppression environment: any interpreter the supervisor
        # did not launch (or one launched before this ran) can still leave bytecode and tool
        # caches in the workspace, where they enter the delta as unreviewable binaries or
        # unattributed paths. Only those named artifacts are removed, and only when each can
        # be proven contained and symlink-free; every other stray path still fails the phase.
        try:
            purge_ephemeral_artifacts(workspace)
        except (UnsafeCleanup, OSError) as exc:
            raise GitSafetyError(f"workspace artifact cleanup failed: {exc}") from exc
        after = self.manifest(workspace)
        if any(":" not in entry for entry in before.values()):
            base_sha = base_sha or self.current_sha()
            before = self.baseline_modes(before, base_sha)
        changed = sorted(path for path, digest in after.items() if before.get(path) != digest)
        deleted = sorted(path for path in before if path not in after)
        all_changes = changed + deleted
        base_modes = {}
        if any(path in before for path in all_changes):
            base_sha = base_sha or self.current_sha()
            base_modes = self.base_modes(base_sha)
        for path in all_changes:
            if is_governance_path(path, governance_documents(self.config)):
                raise GitSafetyError(f"agent modified governance path: {path}")
            if not path_allowed(path, allowed_paths):
                raise GitSafetyError(f"phase changed unattributed path: {path}")
            if (after.get(path, "").startswith("SYMLINK:") or before.get(path, "").startswith("SYMLINK:")
                    or secret_shaped(path)):
                raise GitSafetyError(f"unsafe phase path: {path}")
            target = ensure_safe_relative(workspace, path)
            previous = ""
            if path in before:
                raw = self.base_file(base_sha, path)
                mode, digest = split_entry(before[path])
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise GitSafetyError(f"phase base content differs from baseline: {path}")
                if base_modes.get(path) != mode:
                    raise GitSafetyError(f"phase base mode differs from baseline: {path}")
                previous = raw.decode("utf-8", errors="ignore").replace("\r\n", "\n").replace("\r", "\n")
            if path in after:
                current = target.read_text(encoding="utf-8", errors="ignore")
                if added_text_matches_secret(previous, current):
                    raise GitSafetyError(f"secret-like content in phase path: {path}")
        changes: list[dict[str, Any]] = []
        remaining_added = set(changed)
        remaining_deleted = set(deleted)
        # A byte-identical delete/add pair is represented as a deterministic rename.
        for old in deleted:
            candidates = sorted(path for path in remaining_added if path not in before
                                and split_entry(after[path])[1] == split_entry(before[old])[1])
            if candidates:
                new = candidates[0]
                changes.append({"path": new, "change_type": "renamed", "previous_path": old,
                                **change_entries(after[new], before[old])})
                remaining_added.remove(new); remaining_deleted.remove(old)
        for path in sorted(remaining_added):
            changes.append({"path": path, "change_type": "added" if path not in before else "modified",
                            "previous_path": None, **change_entries(after[path], before.get(path))})
        for path in sorted(remaining_deleted):
            changes.append({"path": path, "change_type": "deleted", "previous_path": path,
                            **change_entries(None, before[path])})
        canonical = json_like(changes).encode()
        digest = hashlib.sha256(canonical).hexdigest()
        return Delta(tuple(changed), tuple(deleted), tuple(changes), digest)

    def apply_and_commit(self, workspace: Path, delta: Delta, phase: Any, base_sha: str) -> str:
        self.ensure_safe(base_sha)
        branch = f"build/phase-{phase.number}"
        if self._git("show-ref", "--verify", f"refs/heads/{branch}", check=False).returncode == 0:
            existing_base = self._git("merge-base", branch, base_sha).stdout.strip()
            integrated = self._git("merge-base", "--is-ancestor", branch, base_sha, check=False).returncode == 0
            if existing_base == base_sha:
                self._git("switch", branch)
            elif integrated:
                # A reopened phase finds the branch its first attempt committed, already merged
                # into this base. Every commit on it is in the base, so nothing is lost by
                # starting it again from the base. A branch with unmerged commits still refuses.
                self._git("switch", "-C", branch, base_sha)
            else:
                raise GitSafetyError("existing phase branch is not pinned to expected base")
        else:
            self._git("switch", "-c", branch, base_sha)
        staged: list[str] = []
        changes = {item["path"]: item for item in delta.changes if item["mode"] is not None}
        for relative in delta.added_or_modified:
            source = ensure_safe_relative(workspace, relative)
            target = ensure_safe_relative(self.root, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            mode = changes[relative]["mode"]
            if git_file_mode(source.stat().st_mode) != mode:
                raise GitSafetyError(f"workspace mode differs from attributed phase delta: {relative}")
            shutil.copyfile(source, target, follow_symlinks=False)
            target.chmod(int(mode, 8) & 0o777)
            staged.append(relative)
        for relative in delta.deleted:
            target = ensure_safe_relative(self.root, relative)
            if target.exists():
                target.unlink()
            staged.append(relative)
        for relative in staged:
            ignored = self._git("check-ignore", "-q", "--", relative, check=False).returncode == 0
            if ignored:
                raise GitSafetyError(f"refusing to stage ignored path: {relative}")
            mode_flags = []
            if relative in changes:
                mode_flags = ["--chmod=+x" if changes[relative]["mode"] == "100755" else "--chmod=-x"]
            self._git("add", *mode_flags, "--", f":(literal){relative}")
        # --no-renames: a moved file is staged as a delete plus an add, and git's rename
        # detection would otherwise list only the new path and fail this comparison.
        names = self._git("diff", "--cached", "--name-only", "--no-renames", "-z", text=False).stdout
        actual = sorted(os.fsdecode(path) for path in names.split(b"\0") if path)
        if actual != sorted(staged):
            raise GitSafetyError("staged paths differ from attributed phase delta")
        if not actual:
            raise GitSafetyError("phase produced no attributable changes")
        for relative, change in changes.items():
            indexed = self._git("ls-files", "--stage", "-z", "--", f":(literal){relative}", text=False).stdout
            if indexed.split(b" ", 1)[0].decode() != change["mode"]:
                raise GitSafetyError(f"staged mode differs from attributed phase delta: {relative}")
            raw = self._git("show", f":{relative}", text=False).stdout
            if hashlib.sha256(raw).hexdigest() != change["digest"]:
                raise GitSafetyError(f"staged content differs from attributed phase delta: {relative}")
        self._git("commit", "-m", f"Complete phase {phase.number}: {phase.name}",
                  "-m", f"Base-SHA: {base_sha}")
        return branch

    def review_evidence(self, workspace: Path, delta: Delta, gate: dict[str, Any], *,
                        base_sha: str | None = None, max_text_bytes: int | None = None) -> dict[str, Any]:
        workspace = workspace.resolve()
        if max_text_bytes is None:
            max_text_bytes = int(self.config.get("limits", {}).get("max_review_file_bytes", DEFAULT_REVIEW_FILE_BYTES))
        declared = {entry["path"] for entry in self.config.get("generated", [])}
        rebuilt = {item["target"]: item for item in gate.get("details", [])
                   if item.get("gate") == "generated_file" and item["passed"]}
        changed_files = []
        tests = []
        for change in delta.changes:
            item = dict(change)
            path = change["path"]
            if change["previous_mode"] and change["mode"] and change["previous_mode"] != change["mode"]:
                item["mode_change"] = f"mode {change['previous_mode']} → {change['mode']}"
            if path in declared:
                match = rebuilt.get(path)
                if not (gate["passed"] and match and change["change_type"] != "deleted" and
                        match["agent_digest"] == match["rebuilt_digest"] == change["digest"] and
                        match.get("agent_mode", "100644") == match.get("rebuilt_mode", "100644") == change["mode"]):
                    raise GitSafetyError(f"Changed generated file has no matching rebuild: {path}")
                item.update(reviewable=True, content=None, content_encoding=REBUILT_COVERAGE_DISPOSITION,
                            summary="Rebuilt by the declared command and matched.",
                            **{key: match[key] for key in ("command", "agent_digest", "rebuilt_digest")})
            elif change["change_type"] == "deleted":
                item.update({"reviewable": True, "content": None, "content_encoding": "deleted"})
            else:
                target = ensure_safe_relative(workspace, change["path"])
                raw = target.read_bytes()
                encoding = "utf-8"
                try:
                    content = raw.decode("utf-8")
                    reviewable = len(raw) <= max_text_bytes
                except UnicodeDecodeError:
                    content, reviewable = None, False
                if content is not None and not reviewable and base_sha and change["change_type"] in {"modified", "renamed"}:
                    # MCPxy phase 7: the brief asked for the smallest edit to a 212 KB file, and the
                    # phase stopped UNREVIEWABLE_DELTA because only whole files were offered. A
                    # changed text file too large to show whole is shown as its diff instead.
                    diff = self._text_diff(base_sha, change, content)
                    if diff is not None and len(diff.encode()) <= max_text_bytes:
                        content, reviewable, encoding = diff, True, "unified_diff"
                if not reviewable and item.get("mode_change") and change["digest"] == change["previous_digest"]:
                    content, reviewable, encoding = item["mode_change"], True, "unified_diff"
                item.update({"reviewable": reviewable,
                             "content": content if reviewable else None,
                             "content_encoding": encoding if reviewable else "binary_or_oversized",
                             "size": len(raw)})
                if reviewable and change["path"].startswith("tests/"):
                    tests.append(content or "")
            changed_files.append(item)
        coverage = [{"path": item["path"], "digest": item["digest"],
                     "change_type": item["change_type"], "reviewable": item["reviewable"],
                     **({"disposition": REBUILT_COVERAGE_DISPOSITION}
                        if item["content_encoding"] == REBUILT_COVERAGE_DISPOSITION else {})}
                    for item in changed_files]
        return {"delta_id": delta.digest, "diff": json_like(changed_files, ensure_ascii=False),
                "changed_files": changed_files, "gates": gate, "tests": "\n\n".join(tests),
                "digest": delta.digest, "coverage": coverage,
                "unreviewable": [item["path"] for item in changed_files if not item["reviewable"]]}

    def base_file(self, base_sha: str, path: str) -> bytes:
        return self._git("show", f"{base_sha}:{path}", text=False).stdout

    def _text_diff(self, base_sha: str, change: dict[str, Any], content: str) -> str | None:
        """The change to one text file as a unified diff against the phase base, or None.

        The old bytes come from the authoritative repository at the phase's base commit, never from
        the agent's clone, whose history the agent can rewrite. They must hash to the digest the
        baseline recorded, or the file stays unreviewable.
        """
        import difflib
        previous = change["previous_path"] if change["change_type"] == "renamed" else change["path"]
        shown = self.runner(["git", "-C", str(self.root), "-c", "core.hooksPath=/dev/null", "show",
                             f"{base_sha}:{previous}"], capture_output=True,
                            env={"PATH": os.environ.get("PATH", ""), "GIT_CONFIG_GLOBAL": "/dev/null",
                                 "GIT_CONFIG_NOSYSTEM": "1"})
        if shown.returncode or hashlib.sha256(shown.stdout).hexdigest() != change.get("previous_digest"):
            return None
        try:
            old = shown.stdout.decode("utf-8")
        except UnicodeDecodeError:
            return None
        lines = difflib.unified_diff(old.splitlines(keepends=True), content.splitlines(keepends=True),
                                     fromfile=f"a/{previous}", tofile=f"b/{change['path']}", n=REVIEW_DIFF_CONTEXT)
        return "".join(lines)

    def integration_branch(self) -> str:
        return self.config["git"].get("integration_branch", DEFAULT_INTEGRATION_BRANCH)

    def integrate(self, phase_branch: str) -> str:
        """Fast-forward the integration branch to a finished phase and leave HEAD on it.

        Phases used to stack on their own branches, so the integration branch never moved
        and every phase was based on the previous phase branch. Now the next phase starts
        from the integration branch, which carries everything accepted so far.

        Fast-forward only. If the integration branch holds commits the phase does not, the
        phase was built on a base the integration branch has moved past; merging would put
        an unreviewed combination on it, so this refuses instead. Idempotent, so a restart
        after a crash part-way through completes rather than fails.
        """
        target = self.integration_branch()
        if self._git("status", "--porcelain=v1", "--untracked-files=all").stdout.strip():
            raise GitSafetyError("uncommitted user work detected; integration branch left untouched")
        for branch in (target, phase_branch):
            if self._git("show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode:
                raise GitSafetyError(f"branch does not exist: {branch}")
        phase_tip = self._git("rev-parse", f"refs/heads/{phase_branch}").stdout.strip()
        if self._git("merge-base", "--is-ancestor", f"refs/heads/{target}", phase_tip,
                     check=False).returncode:
            raise GitSafetyError(f"{target} has commits that {phase_branch} does not; "
                                 "refusing to merge, fast-forward only")
        self._git("switch", target)
        self._git("merge", "--ff-only", phase_tip)
        if self.current_sha() != phase_tip:
            raise GitSafetyError(f"{target} did not fast-forward to {phase_branch}")
        return target

    def pushes_receipts(self) -> bool:
        return (self.config["git"]["push"] and recording_enabled(self.config)
                and self._git("show-ref", "--verify", "--quiet", f"refs/heads/{EVIDENCE_BRANCH}",
                              check=False).returncode == 0)

    def publish(self, phase: Any, *, atomic_receipts: bool = False) -> str:
        git = self.config["git"]
        phase_branch = f"build/phase-{phase.number}"
        if not git["push"]:
            return f"integrated:{self.integrate(phase_branch)}"
        receipts = f"refs/heads/{EVIDENCE_BRANCH}"
        push_receipts = self.pushes_receipts()
        if push_receipts and atomic_receipts:
            self._git("push", "--atomic", "-u", git["remote"], f"{receipts}:{receipts}", phase_branch)
        else:
            if push_receipts:
                self._git("push", git["remote"], f"{receipts}:{receipts}")
            self._git("push", "-u", git["remote"], phase_branch)
        if not git["create_pr"]:
            return "pushed"
        result = self.runner(["gh", "pr", "create", "--fill"], cwd=self.root, text=True, capture_output=True)
        if result.returncode:
            raise GitSafetyError("PR creation failed")
        if phase.merge_policy == "auto" and git["merge"]:
            merged = self.runner(["gh", "pr", "merge", "--auto", "--squash"], cwd=self.root,
                                 text=True, capture_output=True)
            if merged.returncode:
                raise GitSafetyError("PR merge request failed")
            return "auto_merge_requested"
        return "pr_created"


DEFAULT_REVIEW_FILE_BYTES = 100_000
REVIEW_DIFF_CONTEXT = 40
SECRET_SCAN_CHARS = 10_000


def added_text_matches_secret(previous: str, current: str) -> bool:
    current_lines = current.splitlines(keepends=True)
    if previous:
        diff = SequenceMatcher(None, previous.splitlines(keepends=True), current_lines, autojunk=False)
        added_ranges = ((start, end) for tag, _, _, start, end in diff.get_opcodes()
                        if tag in {"insert", "replace"})
    else:
        added_ranges = ((0, len(current_lines)),)
    half_window = SECRET_SCAN_CHARS // 2
    for start, end in added_ranges:
        lines = current_lines[start:end]
        text = "".join(lines)
        # Overlap windows so a match can cross a chunk boundary.
        if any(matches_secret_pattern(text[offset:offset + SECRET_SCAN_CHARS])
               for offset in range(0, len(text), half_window)):
            return True
        # Also check a value split across two adjacent added lines.
        if any(matches_secret_pattern(left.rstrip()[-half_window:] + right.lstrip()[:half_window])
               for left, right in pairwise(lines)):
            return True
    return False


def git_file_mode(mode: int) -> str:
    return "100755" if mode & stat.S_IXUSR else "100644"


def file_entry(raw: bytes, mode: int) -> str:
    return f"{git_file_mode(mode)}:{hashlib.sha256(raw).hexdigest()}"


def split_entry(entry: str | None) -> tuple[str | None, str | None]:
    if entry is None:
        return None, None
    mode, separator, digest = entry.partition(":")
    return (mode, digest) if separator else (None, entry)


def change_entries(current: str | None, previous: str | None) -> dict[str, Any]:
    mode, digest = split_entry(current)
    previous_mode, previous_digest = split_entry(previous)
    return {"mode": mode, "digest": digest if current else "DELETED",
            "previous_mode": previous_mode, "previous_digest": previous_digest}


def path_allowed(path: str, allowed_paths: tuple[str, ...]) -> bool:
    """A prefix ending in `/`, an exact path, or a glob (`docs/**`, `*.md`) from documentation paths."""
    for prefix in allowed_paths:
        if any(char in prefix for char in "*?["):
            if prefix.endswith("/**") and path.startswith(prefix[:-2]):
                return True
            if fnmatch.fnmatchcase(path, prefix):
                return True
        elif path.startswith(prefix) if prefix.endswith("/") else path == prefix:
            return True
    return False


def json_like(value: Any, *, ensure_ascii: bool = True) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=ensure_ascii)
