from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from .governance import LESSONS_PREFIX, is_governance_path
from .lesson_layout import LESSONS_DIR, draft_settings, read_project_lessons
from .lesson_pin import lesson_change_marker
from .skills import governed_prefixes
from .kernel import kernel_identity
from .phases import ConfigurationError, SPECIALIST_BRIEF_DIRECTORY, load_config_text




def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


class TrustError(RuntimeError):
    pass


class TrustStore:
    def __init__(self, repo: Path, control_root: Path, runner: Callable[..., Any] = subprocess.run):
        self.repo = repo.resolve()
        self.root = control_root.resolve()
        self.anchor_path = self.root / "trust.json"
        self.snapshot = self.root / "snapshot"
        self.runner = runner

    def _git(self, *args: str, check: bool = True) -> Any:
        result = self.runner(["git", *args], cwd=self.repo, text=True, capture_output=True)
        if check and result.returncode:
            raise TrustError(result.stderr.strip() or f"git {' '.join(args)} failed")
        return result

    def _blob(self, sha: str, path: str) -> bytes:
        result = self.runner(["git", "cat-file", "blob", f"{sha}:{path}"], cwd=self.repo, capture_output=True)
        if result.returncode:
            raise TrustError(f"cannot read {path} at {sha}")
        data = result.stdout
        return data if isinstance(data, bytes) else data.encode()

    def previous_anchor(self) -> dict[str, Any]:
        try:
            anchor = json.loads(self.anchor_path.read_text())
        except (OSError, ValueError):
            return {}
        return anchor if isinstance(anchor, dict) else {}

    def commit_tree(self, sha: str) -> str:
        return self._git("rev-parse", f"{sha}^{{tree}}").stdout.strip()

    def _changed_paths(self, old: str, new: str, *paths: str) -> set[str] | None:
        result = self._git("diff", "--name-only", "--no-renames", "-z", old, new, "--", *paths, check=False)
        if result.returncode:
            return None
        return set(result.stdout.split("\0")) - {""}

    def _acknowledge_lessons(self, anchor: dict[str, Any]) -> None:
        marker = lesson_change_marker(self.root)
        if marker is None:
            return
        previous = self.previous_anchor()
        sha = anchor["governance_sha"]
        old_sha = previous.get("governance_sha")
        if sha != self._git("rev-parse", "HEAD").stdout.strip():
            return
        if self._git("status", "--porcelain", "--untracked-files=all", "--ignored", "--", LESSONS_DIR).stdout:
            return
        if (previous.get("lesson_change_marker") == marker or not old_sha
                or self._changed_paths(old_sha, sha, LESSONS_DIR)):
            anchor["lesson_change_marker"] = marker

    def lesson_checkpoint_pin(self, previous: dict[str, Any], anchor: dict[str, Any], tree: str) -> bool:
        if not anchor.get("lesson_change_marker") or not previous.get("governance_sha"):
            return False
        if any(previous.get(key) != anchor[key] for key in ("executables", "kernel")):
            return False
        sha = anchor["governance_sha"]
        pinned_changes = self._changed_paths(previous["governance_sha"], sha)
        if pinned_changes is None:
            return False
        governed = previous["manifest"].keys() | anchor["manifest"].keys()
        if any(not path.startswith(LESSONS_PREFIX) for path in pinned_changes & governed):
            return False
        checkpoint_changes = self._changed_paths(tree, sha)
        return bool(checkpoint_changes) and all(path.startswith(LESSONS_PREFIX) for path in checkpoint_changes)

    def initialize(self, sha: str, confirmation: str) -> dict[str, Any]:
        if not re.fullmatch(r"[0-9a-f]{40}", sha) or confirmation != sha:
            raise TrustError("trust initialization requires typed confirmation of a full 40-character SHA")

        resolved = self._git("rev-parse", f"{sha}^{{commit}}").stdout.strip()
        if resolved != sha:
            raise TrustError("trust target did not resolve to the exact commit")

        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

        files = self._git("ls-tree", "-r", "-z", "--name-only", sha).stdout.rstrip("\0").split("\0")
        if "build.yaml" not in files:
            raise TrustError("trusted commit does not contain build.yaml")
        # The governed set depends on the commit's own build.yaml, which is read here only to
        # learn its declared documents; it is validated in full against the staged snapshot.
        try:
            declared = json.loads(self._git("show", f"{sha}:build.yaml").stdout)
        except ValueError as exc:
            raise TrustError(f"trusted build.yaml is not valid JSON: {exc}") from exc
        raw = declared.get("governance_documents", []) if isinstance(declared, dict) else []
        if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
            raise TrustError("governance_documents must be a list of paths")
        documents = (*tuple(raw), *governed_prefixes(declared if isinstance(declared, dict) else {}))
        governed = [path for path in files if is_governance_path(path, documents)]
        skill_prefixes = governed_prefixes(declared if isinstance(declared, dict) else {})
        roster = declared.get("specialists", {}) if isinstance(declared, dict) else {}
        brief_paths = {
            entry["brief"] for entry in roster.values()
            if isinstance(entry, dict) and isinstance(entry.get("brief"), str)
            and entry["brief"].startswith(SPECIALIST_BRIEF_DIRECTORY)
        } if isinstance(roster, dict) else set()
        lesson_files = {path for path in governed if path == LESSONS_DIR or path.startswith(LESSONS_PREFIX)}
        if brief_paths or lesson_files:
            for record in self._git("ls-tree", "-r", "-z", sha).stdout.split("\0"):
                meta, _, path = record.partition("\t")
                if path in brief_paths and meta.split()[0] not in {"100644", "100755"}:
                    raise ConfigurationError(f"specialist brief must be a regular file ({path})")
                if path in lesson_files and meta.split()[0] not in {"100644", "100755"}:
                    raise ConfigurationError(f"lesson file must be a regular file ({path})")
        modes = {}
        if skill_prefixes:
            for line in self._git("ls-tree", "-r", sha).stdout.splitlines():
                meta, _, path = line.partition("\t")
                if path.startswith(skill_prefixes) and meta.split()[0] == "100755":
                    modes[path] = "100755"

        staging = self.root / f".snapshot-staging-{sha}"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True, mode=0o700)

        try:
            manifest: dict[str, str] = {}

            for governed_path in governed:
                if governed_path in brief_paths or governed_path in lesson_files or governed_path.startswith(skill_prefixes):
                    # Preserve the exact bytes of skills, specialist briefs and lessons.
                    content = self._blob(sha, governed_path)
                else:
                    content = self._git("show", f"{sha}:{governed_path}").stdout.encode()
                destination = staging / governed_path
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)
                os.chmod(destination, 0o400)
                manifest[governed_path] = sha256_bytes(content)

            digest = sha256_bytes(json.dumps(manifest, sort_keys=True).encode())
            config = load_config_text((staging / "build.yaml").read_text(), staging)
            read_project_lessons(staging / LESSONS_DIR, optional=True)
            # The snapshot holds only governed files. Check output directories against the
            # pinned commit, which may differ from the working tree.
            for entry in config["generated"]:
                path = entry["path"]
                if any(file.startswith(path + "/") for file in files):
                    raise ConfigurationError(f"generated path must name a file ({path})")

            executables: dict[str, dict[str, str]] = {}
            commands = {role: settings["command"] for role, settings in config["roles"].items()
                        if settings.get("mode") not in {"interactive", "debate"}}
            draft = draft_settings(config)
            if draft is not None:
                commands["lesson_draft"] = draft["command"]
            for role, command in commands.items():
                requested = command[0]
                resolved_executable = (
                    shutil.which(requested)
                    if not Path(requested).is_absolute()
                    else requested
                )

                if not resolved_executable or not Path(resolved_executable).is_file():
                    raise TrustError(f"cannot pin unavailable {role} executable: {requested}")

                executable_path = Path(resolved_executable).resolve()
                executables[role] = {
                    "path": str(executable_path),
                    "sha256": sha256_bytes(executable_path.read_bytes()),
                }

            anchor = {
                "governance_sha": sha,
                "snapshot_digest": digest,
                **({"skill_modes": modes} if modes else {}),
                "manifest": manifest,
                "executables": executables,
                "kernel": kernel_identity(),
            }

            self._acknowledge_lessons(anchor)

            previous_snapshot = self.root / ".snapshot-previous"
            if previous_snapshot.exists():
                shutil.rmtree(previous_snapshot)

            if self.snapshot.exists():
                self.snapshot.rename(previous_snapshot)

            staging.rename(self.snapshot)

            anchor_tmp = self.root / ".trust.json.tmp"
            anchor_tmp.write_text(json.dumps(anchor, indent=2, sort_keys=True) + "\n")
            os.chmod(anchor_tmp, 0o600)
            os.replace(anchor_tmp, self.anchor_path)

            if previous_snapshot.exists():
                shutil.rmtree(previous_snapshot)

            return anchor

        except Exception:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)

            previous_snapshot = self.root / ".snapshot-previous"

            if previous_snapshot.exists():
                if self.snapshot.exists():
                    shutil.rmtree(self.snapshot, ignore_errors=True)
                previous_snapshot.rename(self.snapshot)

            anchor_tmp = self.root / ".trust.json.tmp"
            if anchor_tmp.exists():
                anchor_tmp.unlink(missing_ok=True)

            raise

    def load(self) -> dict[str, Any]:
        try:
            anchor = json.loads(self.anchor_path.read_text())
        except (OSError, ValueError) as exc:
            raise TrustError("no commit is pinned yet; run buildctl trust init --to <sha> --confirm <sha>") from exc
        for path, expected in anchor["manifest"].items():
            candidate = self.snapshot / path
            try:
                actual = sha256_bytes(candidate.read_bytes())
            except OSError as exc:
                raise TrustError(f"the pinned copy of {path} is missing") from exc
            if actual != expected:
                raise TrustError(f"the pinned copy of {path} was changed after pinning")
        digest = sha256_bytes(json.dumps(anchor["manifest"], sort_keys=True).encode())
        if digest != anchor["snapshot_digest"]:
            raise TrustError("the pinned copy doesn't match its own manifest")
        self._verify_kernel(anchor)
        return anchor

    @staticmethod
    def _verify_kernel(anchor: dict[str, Any]) -> None:
        """Refuse to run under a supervisor other than the one the operator trusted.

        The governance SHA pins the repository's rules, but the code enforcing them is
        installed separately. Upgrading, editing or reinstalling the package changes the
        enforcer, so it requires the same explicit `trust init` a governance change does.
        """
        pinned = anchor.get("kernel")
        if not isinstance(pinned, dict) or not isinstance(pinned.get("digest"), str):
            raise TrustError("the pin was made by an older buildctl; pin the commit again with buildctl trust init")
        current = kernel_identity()
        if current["digest"] != pinned["digest"]:
            raise TrustError(f"buildctl changed since the commit was pinned (pinned with {pinned.get('version')} "
                             f"{pinned['digest'][:12]}, running {current['version']} {current['digest'][:12]}); "
                             "pin the commit again with buildctl trust init to accept it")

    def config(self) -> dict[str, Any]:
        self.load()
        return load_config_text((self.snapshot / "build.yaml").read_text(), self.snapshot)

    @staticmethod
    def is_governance_path(path: str, documents: tuple[str, ...] | list[str] = ()) -> bool:
        return is_governance_path(path, documents)
