"""Read the host release check for the build branch."""
import json
import re
from pathlib import Path

from .git import GitManager
from .phases import load_config
from .state import StateStore
from .trust import TrustStore

NONE = "No release check for this commit."


def _result(path: Path) -> tuple[str, str | None]:
    report = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(report, dict):
        raise ValueError
    commit, steps = report.get("commit"), report.get("steps")
    output_dir = report.get("output_dir")
    if (not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit)
            or not isinstance(output_dir, str) or not output_dir.strip()
            or not isinstance(steps, list) or not steps):
        raise ValueError
    failed = None
    skipped = False
    for step in steps:
        if not isinstance(step, dict):
            raise ValueError
        name, status = step.get("name"), step.get("status")
        if (not isinstance(name, str) or not name.strip() or not name.isprintable()
                or status not in ("passed", "failed", "skipped")):
            raise ValueError
        if status == "failed" and failed is None:
            failed = name.strip()
        skipped |= status == "skipped"
    if report.get("status") != ("failed" if failed else "passed") or (skipped and not failed):
        raise ValueError
    return commit, failed


def _build_head(repo: Path, control: Path) -> str:
    trust = TrustStore(repo, control)
    config = trust.config() if trust.anchor_path.is_file() else load_config(repo / "build.yaml")
    git = GitManager(repo, config)
    branch = git.integration_branch()
    if config["git"]["push"]:
        approval = StateStore(control).load().pending_approval
        if approval and approval.checkpoint == "mvp_completion":
            branch = f"build/phase-{approval.phase}"
        else:
            return git.current_sha()
    return git._git("rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}").stdout.strip()


def read_release_check(repo: Path, control: Path) -> dict[str, str]:
    try:
        commit, failed = _result(control / "release-check.json")
    except FileNotFoundError:
        return {"status": "none", "message": NONE}
    except (OSError, ValueError, RecursionError):
        return {"status": "none", "message": f"{NONE} The saved result is invalid or unreadable."}
    try:
        head = _build_head(repo, control)
    except (RuntimeError, OSError, ValueError, KeyError, TypeError):
        return {"status": "none", "message": f"{NONE} Could not find the build branch commit."}
    if commit != head:
        return {"status": "stale", "message": "Release check ran for a different commit."}
    if failed:
        return {"status": "failed", "message": f"Release check failed at {failed}."}
    return {"status": "passed", "message": "Release check passed for this commit."}
