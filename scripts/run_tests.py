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
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITES = (("tests", "."), ("ui/uitests", "ui"), ("drafts/draftstests", "drafts"),
          ("discover/discovertests", "discover"))


def main() -> int:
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
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
