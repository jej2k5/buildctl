"""Run every buildctl test suite from this checkout, the way the build's gate runs them.

    python scripts/run_tests.py

The kernel, the UI, drafts and discover each keep their tests next to their package. Running
them from one process with all four packages on the path means a UI test that needs drafts
finds it, instead of skipping. Run it with an interpreter that has the UI's optional
dependency (Textual) and no installed buildctl, so every import resolves to this checkout.

This file is governed by the build (build.yaml lists it), so a phase can't weaken it.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITES = (("tests", "."), ("ui/uitests", "ui"), ("drafts/draftstests", "drafts"),
          ("discover/discovertests", "discover"))


def _writable(path: Path) -> bool:
    try:
        with tempfile.NamedTemporaryFile(dir=path):
            return True
    except OSError:
        return False


def keep_temporary_files_out() -> None:
    """Point temporary files away from this checkout.

    Inside a sandbox the usual temporary folder can be unwritable, and Python then falls back to
    the current folder: the phase workspace. Files left there are changes no step accounts for,
    and buildctl stops the phase. Send them to the sandbox's own home instead.
    """
    current = Path(tempfile.gettempdir()).resolve()
    if not current.is_relative_to(ROOT) and _writable(current):
        return
    for candidate in (Path(os.environ.get("TMPDIR", "")), Path.home() / "tmp", Path.home() / ".cache" / "buildctl-tests"):
        if not str(candidate) or candidate == Path("."):
            continue
        candidate = candidate.resolve()
        if candidate.is_relative_to(ROOT):
            continue
        try:
            candidate.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        if _writable(candidate):
            os.environ["TMPDIR"] = tempfile.tempdir = str(candidate)
            return
    print("No writable temporary folder outside the workspace; temporary files may land here.", flush=True)


def main() -> int:
    keep_temporary_files_out()
    before = set(ROOT.iterdir())
    if os.environ.pop("BUILDCTL_GATE_PROCESS", None) == "1":
        # Inside buildctl's gate. The tests save throwaway build state in their own temporary
        # folders, which the gate's state guard refuses; the sandbox already denies the real
        # control root, so clearing the guard for these processes exposes nothing. Tests that
        # start a sandbox of their own can't nest it inside the gate's, so they skip here and
        # run when this script runs on the host.
        os.environ["BUILDCTL_TESTS_IN_GATE"] = "1"
        print("Inside the gate: tests that start their own sandbox are skipped; run this on the host for those.",
              flush=True)
    paths = [str(ROOT / top) for top in (".", "ui", "drafts", "discover")]
    sys.path[:0] = paths
    # Some tests start a package as a subprocess (`python -m buildctl_drafts`); they inherit this.
    os.environ["PYTHONPATH"] = os.pathsep.join(paths + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p])
    loader = unittest.TestLoader()
    failed = False
    for start, top in SUITES:
        print(f"== {start}", flush=True)
        suite = loader.discover(str(ROOT / start), top_level_dir=str(ROOT / top))
        result = unittest.TextTestRunner(verbosity=1).run(suite)
        failed = failed or not result.wasSuccessful()
    # Anything a test left at the top of the checkout that wasn't there before is scratch.
    for leftover in sorted(set(ROOT.iterdir()) - before):
        if leftover.name.startswith(("buildctl-", "tmp")) and leftover.is_dir():
            shutil.rmtree(leftover, ignore_errors=True)
            print(f"Removed scratch a test left in the checkout: {leftover.name}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
