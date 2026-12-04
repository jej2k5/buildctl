#!/usr/bin/env python3
"""Run one paid review round per arm against the same seeded phase."""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[1] / "benchmarks" / "specialists"
ARMS = (("generalist", False, False), ("specialists-cache-on", True, False),
        ("specialists-cache-off", True, True))
TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_rows(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def score_findings(findings, answer_key):
    caught = set()
    false_findings = []
    duplicates = 0
    for finding in findings:
        diagnosis = " ".join(finding.get(field, "") for field in
                             ("claim", "rationale", "required_change"))
        matches = {
            bug["id"] for bug in answer_key
            if finding["line"] in bug["evidence"].get(finding["path"], [])
            and all(re.search(term, diagnosis, re.IGNORECASE) for term in bug["terms"])
        }
        if not matches:
            false_findings.append(finding)
        elif matches <= caught:
            duplicates += 1
        caught.update(matches)
    return {
        "bugs_caught": sorted(caught),
        "bugs_missed": sorted({bug["id"] for bug in answer_key} - caught),
        "false_findings": false_findings,
        "duplicate_findings": duplicates,
    }


def summarize_usage(rows, expected_calls):
    reviews = [row for row in rows if row["phase"] == 1 and row["role"] == "reviewer"]
    dollar_calls = [row["reported_usage"]["reported_cost_usd"] for row in reviews
                    if "reported_cost_usd" in row["reported_usage"]]
    codex = [row["reported_usage"] for row in rows if row["phase"] == 1 and row["cli"] == "codex"]
    return {
        "calls": len(reviews),
        "calls_reporting_dollars": len(dollar_calls),
        "reported_total": sum((Decimal(str(value)) for value in dollar_calls), Decimal(0))
        if dollar_calls else None,
        "complete_dollars": len(dollar_calls) == len(reviews) == expected_calls,
        "codex_calls": len(codex),
        "codex_tokens": {field: sum(usage[field] for usage in codex if field in usage)
                         for field in TOKEN_FIELDS if any(field in usage for usage in codex)},
    }


def prepare_repo(repo, specialists, disable_cache):
    shutil.copytree(FIXTURE / "base", repo)
    shutil.copytree(FIXTURE / "prompts", repo / "prompts")
    config = read_json(FIXTURE / "build.json")
    reviewer = config["roles"]["reviewer"]
    reviewer["disable_prompt_cache"] = disable_cache
    if specialists:
        config["phases"][0]["specialists"] = [
            {"name": name, "reason": entry["reason"]} for name, entry in config["specialists"].items()
        ]
    else:
        del config["specialists"]
        reviewer["command"] += ["--disallowedTools", "Agent,Task"]

    change = FIXTURE / "change"
    files = sorted(path.relative_to(change).as_posix() for path in change.rglob("*") if path.is_file())
    result = {"status": "complete", "summary": "Applied the list change.", "tests": [],
              "files_changed": files, "risks": [], "architecture_questions": []}
    # Pass the fixture bytes to the local implementer. The answer key stays outside the repo.
    commands = [
        f"printf '%s' {shlex.quote((change / path).read_text(encoding='utf-8'))} > {shlex.quote(path)}"
        for path in files
    ]
    commands.append(f'printf "%s\\n" {shlex.quote(json.dumps(result))} > "$1"')
    shell = "\n".join(commands).replace("{", "{{").replace("}", "}}")
    config["roles"]["implementer"]["command"] = ["/bin/sh", "-ec", shell, "seed-change", "{output}"]
    (repo / "build.yaml").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return config


def git(repo, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    for key in list(env):
        if key.startswith("GIT_") and key not in {"GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM"}:
            del env[key]
    return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=repo,
                                   env=env, text=True).strip()


def run_arm(directory, executable, specialists, disable_cache, answer_key):
    repo, control, scratch = (directory / name for name in ("repo", "control", "scratch"))
    scratch.mkdir(parents=True)
    config = prepare_repo(repo, specialists, disable_cache)
    expected_calls = len(config["specialists"]) + 1 if specialists else 1
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", ".")
    git(repo, "config", "user.name", "Benchmark")
    git(repo, "config", "user.email", "benchmark@example.invalid")
    git(repo, "commit", "-qm", "Fixture base")
    sha = git(repo, "rev-parse", "HEAD")
    env = dict(os.environ, BUILDCTL_STATE_DIR=str(control), TMPDIR=str(scratch))
    for key in list(env):
        if key.startswith("GIT_") or key in {"PYTHONPATH", "DISABLE_PROMPT_CACHING"}:
            env.pop(key)
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def cli(*args):
        return subprocess.run([executable, "--repo", str(repo), *args], cwd=directory,
                              env=env, capture_output=True, text=True)

    log = directory / "cli.log"
    for args in (("trust", "init", "--to", sha, "--confirm", sha), ("isolation", "verify"), ("phase", "1")):
        result = cli(*args)
        with log.open("a", encoding="utf-8") as stream:
            stream.write(f"$ buildctl {' '.join(args)}\n{result.stdout}{result.stderr}\n")
        if result.returncode and args[0] != "phase":
            return None, {}, f"buildctl {' '.join(args[:2])} failed. See {log}."

    rows = read_rows(control / "usage.jsonl")
    usage = summarize_usage(rows, expected_calls)
    # A blocking finding can stop the phase after a valid review. A rejected report cannot score.
    accepted = any(row["event_type"] == "review_reduced" for row in read_rows(control / "audit.jsonl"))
    if not accepted or usage["calls"] != expected_calls:
        return None, usage, f"Expected one validated review round with {expected_calls} calls. See {log}."
    report = read_json(control / "artifacts" / "phase-1" / "REVIEW_RESULT-1.json")
    return score_findings(report["findings"], answer_key), usage, None


def money(value):
    return "n/a" if value is None else f"${value:.4f}"


def write_report(path, results, bug_count):
    lines = [
        "# Specialist review benchmark", "",
        "Scores use citation and diagnosis matches. Inspect the raw findings to check disputed matches.",
        "Dollars come from the usage logs. Missing amounts and zero catches leave cost per bug blank.", "",
        "| Review | Bugs caught | False findings* | Reported USD | USD per bug | Codex tokens |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    details = []
    for name, score, usage, error in results:
        count = len(score["bugs_caught"]) if score is not None else 0
        total = usage.get("reported_total")
        per_bug = total / count if count and usage["complete_dollars"] else None
        catches = f"{count}/{bug_count}" if score is not None else "n/a"
        false_count = len(score["false_findings"]) if score is not None else "n/a"
        tokens = ", ".join(f"{key} {value:,}" for key, value in usage.get("codex_tokens", {}).items())
        tokens = tokens or ("unreported" if usage.get("codex_calls") else "no calls" if usage else "n/a")
        dollars = money(total)
        if total is not None and not usage["complete_dollars"]:
            dollars += f" (partial, {usage['calls_reporting_dollars']}/{usage['calls']} calls)"
        lines.append(f"| {name} | {catches} | {false_count} | {dollars} | {money(per_bug)} | {tokens} |")
        if error:
            details.append(f"- **{name}**. {error}")
        else:
            caught = ", ".join(score["bugs_caught"]) or "none"
            missed = ", ".join(score["bugs_missed"]) or "none"
            details.append(f"- **{name}** caught {caught}. Missed {missed}. "
                           f"Duplicate matches {score['duplicate_findings']}.")
        if score is not None:
            (path.parent / name / "score.json").write_text(json.dumps(score, indent=2) + "\n", encoding="utf-8")
    lines += ["", "*Unmatched findings. A different citation or wording can also cause a miss.", "", *details]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spend", action="store_true", help="authorize real Claude Code review calls")
    parser.add_argument("--buildctl", default="buildctl", help="installed buildctl executable")
    args = parser.parse_args(argv)
    if not args.spend:
        parser.error("Pass --spend to authorize paid review calls.")
    executable = shutil.which(args.buildctl)
    if not executable:
        parser.error("Install buildctl with specialist reviews and put it on PATH or pass --buildctl.")
    executable = os.path.abspath(executable)
    if not shutil.which("claude") or not os.environ.get("ANTHROPIC_API_KEY"):
        parser.error("Install Claude Code and set ANTHROPIC_API_KEY before starting the benchmark.")

    config = read_json(FIXTURE / "build.json")
    calls = 1 + 2 * (len(config["specialists"]) + 1)
    print(f"Expected cost about ${calls * 5} for {calls} Claude Code calls at $5 each. "
          "This estimate uses past review costs. Actual charges may differ.", flush=True)
    answer_key = read_json(FIXTURE / "answer_key.json")
    temp_root = Path(tempfile.gettempdir()).resolve()
    if temp_root.is_relative_to(FIXTURE.parents[1]):
        parser.error("Set TMPDIR to a directory outside the source checkout.")
    directory = Path(tempfile.mkdtemp(prefix="buildctl-specialists-", dir=temp_root))
    report = directory / "report.md"
    print(f"Report and review logs will be saved in {directory}.", flush=True)
    results = []
    for name, specialists, disable_cache in ARMS:
        print(f"Running {name}.", flush=True)
        try:
            score, usage, error = run_arm(directory / name, executable, specialists, disable_cache, answer_key)
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
            score, usage, error = None, {}, str(exc)
        results.append((name, score, usage, error))
        write_report(report, results, len(answer_key))
        if error:
            print(error, flush=True)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
