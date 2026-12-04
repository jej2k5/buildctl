import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from scripts import benchmark_specialists as benchmark


FAKE_CLAUDE = r'''
import json
import os
import sys

prompt = sys.stdin.read()
binding = json.JSONDecoder().raw_decode(prompt.split("TRUSTED DELTA BINDING\n", 1)[1])[0]
fields = ("protocol_version", "governance_sha", "snapshot_digest", "base_sha",
          "phase", "delta_id", "evidence_digest", "reviewer")
report = {field: binding[field] for field in fields}
combining = 'label="partial_reviews"' in prompt
specialist = 'label="specialist_brief"' in prompt or "Review only the paths" in prompt
cache_off = os.environ.get("DISABLE_PROMPT_CACHING") == "1"
assert "Read,Grep,Glob" in sys.argv
assert "Agent,Task" in sys.argv
coverage, findings = [], []
for item in binding["coverage_obligations"]:
    path = item["path"]
    claim = None
    if path == "ui/items.js" and not combining:
        claim = (3, "archive_filter", "The filter keeps archived items.")
    if path == "data/items.py" and specialist:
        claim = (3, "limit", "The query subtracts one from the limit.")
    if path == "api/items.py" and combining:
        claim = (2, "response", "The API sends results while the UI reads items.")
    if path == "migrations/002_archive.sql" and combining and cache_off:
        claim = (1, "archive_column", "The migration creates is_archived but the query needs archived.")
    if path == "migrations/002_archive.sql" and not specialist and not combining:
        claim = (1, "imaginary_problem", "The migration needs a different filename.")
    if claim:
        line, key, text = claim
        findings.append(dict(id=key, path=path, line=line, claim_key=key, claim=text,
                             rationale=text, required_change=text, evidence_digest=item["digest"],
                             violated_invariant=key, severity="HIGH", kind="correctness",
                             status="open", treatment="fix"))
    coverage.append(dict(path=path, digest=item["digest"], change_type=item["change_type"],
                         disposition="finding_refs" if claim else "clear",
                         finding_refs=[claim[1]] if claim else [], unreviewed=False))
report.update(schema_version=2, attempt=1, verdict="REMEDIATE" if findings else "PASS",
              findings=findings, coverage=coverage)
print(json.dumps(dict(type="result", result=json.dumps(report),
                      total_cost_usd=0.20 if cache_off else 0.30)))
'''


class BenchmarkSpecialistsTests(unittest.TestCase):
    def test_answer_key_matches_independent_fixture_failures(self):
        fixture = benchmark.FIXTURE
        base, change = fixture / "base", fixture / "change"
        key = benchmark.read_json(fixture / "answer_key.json")
        self.assertEqual(len({bug["id"] for bug in key}), 4)
        self.assertEqual(sum("/" in bug["area"] for bug in key), 2)
        for bug in key:
            self.assertEqual(set(bug["evidence"]), set(bug["files"]))
            for path, anchors in bug["evidence"].items():
                lines = (change / path).read_text().splitlines()
                previous = (base / path).read_text().splitlines() if (base / path).exists() else []
                for line in anchors:
                    self.assertGreaterEqual(line, 1)
                    self.assertLessEqual(line, len(lines))
                    self.assertNotIn(lines[line - 1], previous)

        ui = (change / "ui/items.js").read_text()
        self.assertIn(".filter(item => item.archived)", ui)
        self.assertIn("response.items", ui)
        api, data = {}, {}
        exec((change / "api/items.py").read_text(), api)
        exec((change / "data/items.py").read_text(), data)
        self.assertEqual(api["response"]([]), {"results": [], "total": 0})
        with contextlib.closing(sqlite3.connect(":memory:")) as db:
            db.executescript((base / "migrations/001_items.sql").read_text())
            db.execute("INSERT INTO items VALUES ('A'), ('B')")
            db.executescript((change / "migrations/002_archive.sql").read_text())
            with self.assertRaisesRegex(sqlite3.OperationalError, "no such column: archived"):
                data["list_items"](db, 2)
            db.execute("ALTER TABLE items RENAME COLUMN is_archived TO archived")
            self.assertEqual(data["list_items"](db, 2), [("A", 0)])

    def test_no_spend_stops_before_executable_lookup(self):
        stderr = io.StringIO()
        with patch.object(benchmark.shutil, "which", side_effect=AssertionError), contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as stop:
                benchmark.main([])
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("--spend", stderr.getvalue())

    def test_incomplete_cost_and_codex_usage(self):
        rows = [
            dict(phase=1, role="reviewer", cli="claude", reserved_usd=70,
                 reported_usage={"reported_cost_usd": 0.12}),
            dict(phase=1, role="reviewer", cli="claude", reserved_usd=50, reported_usage={}),
            dict(phase=1, role="implementer", cli="codex",
                 reported_usage={"input_tokens": 20, "cached_input_tokens": 10, "output_tokens": 3}),
            dict(phase=1, role="implementer", cli="codex",
                 reported_usage={"input_tokens": 10, "output_tokens": 2}),
        ]
        usage = benchmark.summarize_usage(rows, 2)
        self.assertEqual(usage["reported_total"], Decimal("0.12"))
        self.assertFalse(usage["complete_dollars"])
        self.assertEqual(usage["codex_tokens"],
                         {"input_tokens": 30, "cached_input_tokens": 10, "output_tokens": 5})

    def test_cli_rounds_with_fake_reviewers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            claude = root / "claude"
            claude.write_text(f"#!{sys.executable}\n" + FAKE_CLAUDE)
            claude.chmod(0o700)
            executable = root / "buildctl"
            source = Path(__file__).resolve().parents[1]
            executable.write_text(f"""#!{sys.executable}
import sys
from unittest.mock import patch
sys.path.insert(0, {str(source)!r})
from buildctl import buildctl
from buildctl.supervisor.isolation import IsolationBackend

class TestBackend(IsolationBackend):
    name = "benchmark-test"
    def command(self, argv, context):
        return argv

with patch.object(buildctl, "production_backend", TestBackend), patch.object(buildctl, "verify_backend"):
    raise SystemExit(buildctl.main())
""")
            executable.chmod(0o700)
            run = root / "run"
            with patch.dict(os.environ, {
                "PATH": str(root) + os.pathsep + os.environ["PATH"],
                "ANTHROPIC_API_KEY": "fixture",
                "DISABLE_PROMPT_CACHING": "1",
            }):
                key = benchmark.read_json(benchmark.FIXTURE / "answer_key.json")
                results = []
                for name, specialists, cache_off in benchmark.ARMS:
                    directory = run / name
                    score, usage, error = benchmark.run_arm(directory, str(executable), specialists, cache_off, key)
                    self.assertIsNone(error, (directory / "cli.log").read_text())
                    results.append((name, score, usage, error))
            benchmark.write_report(run / "report.md", results, len(key))
            report = (run / "report.md").read_text()
            self.assertIn("| generalist | 1/4 | 1 | $0.3000 | $0.3000 | no calls |", report)
            self.assertIn("| specialists-cache-on | 3/4 | 0 | $1.5000 | $0.5000 | no calls |", report)
            self.assertIn("| specialists-cache-off | 4/4 | 0 | $1.0000 | $0.2500 | no calls |", report)
