"""Fetch project history on the host into a separate Git namespace."""

from __future__ import annotations

import fcntl
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .git import GitSafetyError

HISTORY_PREFIX = "refs/buildctl/history/"
HISTORY_REMOTE_PREFIX = "refs/buildctl/history-remote/"
SCP_ADDRESS = re.compile(r"(?:[\w.-]+@)?(?:[\w][\w.-]*|\[[\da-fA-F:]+\]):[^:\s].*")


def fetch_address(root: Path, address: str) -> str:
    """Validate before starting Git, and make local paths unambiguous."""
    if not address or address.startswith("-") or any(ord(char) < 32 or ord(char) == 127 for char in address):
        raise GitSafetyError("Invalid history remote address.")
    if "://" in address:
        try:
            parsed = urlsplit(address)
            if parsed.scheme in {"https", "ssh"} and parsed.hostname and not parsed.hostname.startswith("-"):
                return address
            if parsed.scheme == "file" and not parsed.netloc and parsed.path.startswith("/"):
                path = unquote(parsed.path)
                if not any(ord(char) < 32 or ord(char) == 127 for char in path):
                    return str(Path(path).resolve())
        except ValueError:
            pass
    elif address.startswith(("/", "./", "../")) or ":" not in address:
        return str((root / address).resolve())
    elif SCP_ADDRESS.fullmatch(address):
        return address
    raise GitSafetyError("History remotes must use HTTPS, SSH or a local path.")


def safe_fetch(root: Path, address: str, refspec: str, *, runner=subprocess.run) -> None:
    """Fetch an explicit refspec without checking out or running repository content."""
    address = fetch_address(root, address)
    settings = ("PATH", "LANG", "LC_ALL", "HOME", "SSH_AUTH_SOCK", "XDG_CONFIG_HOME",
                "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM",
                "http_proxy", "https_proxy", "all_proxy", "no_proxy",
                "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")
    env = {key: os.environ[key] for key in settings if key in os.environ}
    env.update(GIT_ALLOW_PROTOCOL="https:ssh:file", GIT_TERMINAL_PROMPT="0")
    result = runner(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.allow=never", "-c", "fetch.pruneTags=false",
         "fetch", "--atomic", "--no-tags", "--prune", "--no-recurse-submodules",
         "--no-auto-maintenance", "--no-write-fetch-head", "--refmap=",
         "--", address, refspec],
        cwd=root, env=env, capture_output=True, text=True,
    )
    if result.returncode:
        raise GitSafetyError("Could not fetch project history. Check the remote address and access.")


def fetch_history(root: Path, address: str, runner=subprocess.run) -> None:
    address = fetch_address(root, address)
    try:
        env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL") if key in os.environ}
        common_dir = runner(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=root, env=env, capture_output=True, text=True,
        )
        if common_dir.returncode or not common_dir.stdout.strip():
            raise GitSafetyError("Could not locate the Git directory for project history.")
        lock_path = Path(common_dir.stdout.removesuffix("\n")) / "buildctl-history-fetch.lock"
        with lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            safe_fetch(root, address, f"+{HISTORY_PREFIX}*:{HISTORY_REMOTE_PREFIX}*", runner=runner)
    except OSError as exc:
        raise GitSafetyError("Could not fetch project history.") from exc
