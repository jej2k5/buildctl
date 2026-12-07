"""Reading the build and pulling levers, shared by the web console and the TUI.

Reads go through the kernel's read model. Every change goes through the `buildctl` CLI, run as
a subprocess, so the kernel's own checks, lock and audit apply exactly as they do in a terminal.
Before a lever runs, the model is read again: the lever must still be enabled, the state must
still be the generation the operator was looking at, and the typed confirmation must match the
evidence the kernel names.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from buildctl.buildctl import control_root_for
from buildctl.supervisor.debate import OPERATOR_ANSWERS
from buildctl.supervisor.budget import PHASE_COST_LIMIT
from buildctl.supervisor.evidence import EvidenceError, _read_cached, activity as evidence_activity, record_lines
from buildctl.supervisor.inspect import _artifacts, _latest_review, audit_events, inspect
from buildctl.supervisor.phases import ConfigurationError, load_config
from buildctl.supervisor.phaseview import documentation_detail, step_of
from buildctl.supervisor.state import BuildState, StateStore
from buildctl.supervisor.trust import TrustError, TrustStore

from . import cli
from . import drafts as drafts_view
from . import specialists_view


class DraftTrustStore(TrustStore):
    # Drafts check the snapshot's integrity and can use it after a kernel upgrade.
    @staticmethod
    def _verify_kernel(anchor: dict[str, Any]) -> None:
        pass


class Refused(Exception):
    """The lever was not pulled. The message says why, in the operator's terms."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status



PLAN_PHASE = re.compile(r"^(\d+)\. (.+)$")
PLAN_NOTE = re.compile(r"^(Before|After) phase (\d+), the operator: (.+)$")
PLAN_DECISION = re.compile(r"^- \*\*(D-\d+)\*\*(?: \(([^)]*)\))?: (.+)$")
PLAN_RISK = re.compile(r"^- \*\*([FQ]-\d+)\*\*: (?:(CRITICAL|HIGH|MEDIUM|LOW) finding: )?(.+?)(?: Accepted by ([^:]+): (.+))?$")


def read_plan(roadmap: str, decisions: str, risks: str, sha: str | None) -> dict[str, Any]:
    """Parse the discovery documents buildctl-discover renders. Pure: text in, plain data out."""
    outcomes: dict[int, str] = {}
    notes: dict[str, dict[int, str]] = {"before": {}, "after": {}}
    current = None
    for line in roadmap.splitlines():
        phase = PLAN_PHASE.match(line)
        if phase:
            current = int(phase.group(1))
            continue
        if current is not None and line.startswith("   ") and line.strip():
            outcomes[current] = line.strip()
            continue
        note = PLAN_NOTE.match(line)
        if note:
            notes[note.group(1).lower()][int(note.group(2))] = note.group(3)
        if not line.strip() or not line.startswith(" "):
            current = None if not phase else current
    section = "General"
    found = []
    for line in decisions.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        match = PLAN_DECISION.match(line)
        if match and section not in ("Superseded",):
            found.append({"id": match.group(1), "section": section, "text": match.group(3)})
    accepted = []
    for line in risks.splitlines():
        match = PLAN_RISK.match(line)
        if match:
            accepted.append({"id": match.group(1), "severity": match.group(2), "text": match.group(3),
                             "accepted_by": (match.group(4) or "").strip() or None, "reason": match.group(5)})
    return {"sha": sha, "outcomes": outcomes, "notes": notes, "decisions": found, "risks": accepted,
            "has_lines": bool(outcomes or notes["before"] or notes["after"])}


@dataclass
class Job:
    id: str
    argv: list[str]
    pid: int
    log: str
    started_at: float
    detached: bool
    returncode: int | None = None
    output: str = ""
    program: str = "buildctl"


@dataclass
class Build:
    repo: Path
    control_root: Path
    demo: str | None = None
    jobs: list[Job] = field(default_factory=list)

    @classmethod
    def open(cls, repo: Path, control_root: Path | None = None, demo: str | None = None) -> "Build":
        return cls(repo.resolve(), (control_root or control_root_for(repo)).resolve(), demo)

    def model(self) -> dict[str, Any]:
        value = inspect(self.repo, self.control_root)
        approval = value["state"]["pending_approval"]
        if approval and approval["checkpoint"] == "mvp_completion":
            value["release_check"] = self.release_check()
        if self.demo == "running":
            from .demo import running_heartbeat

            value["heartbeat"] = running_heartbeat(value)
        heartbeat = value["heartbeat"]
        if step := heartbeat.get("step"):
            if step == "process-result":
                phase = next((p for p in value["phases"] if p["number"] == heartbeat["phase"]), {})
                latest = max((op for op in phase.get("operations", []) if op.get("started_at")),
                             key=lambda op: op["started_at"], default={})
                step = latest.get("id", step)
            kind = step.split(":")[1] if step.count(":") >= 2 else step
            heartbeat["track_step"] = {
                "prepare": "Implement", "commit": "Commit", "publish": "Commit",
            }.get(kind) or ("Review" if kind.startswith("debate") else step_of(kind))
        value["demo"] = self.demo
        value["plan"] = self.plan(self.trusted_sha(value))
        if any(phase.get("specialists") for phase in value["phases"]) and value["config"]["source"] != "trusted snapshot":
            try:
                config = load_config(self.repo / "build.yaml")
                self._plan_specialists(value["plan"], config, self._working_brief)
            except ConfigurationError:
                pass
        state = self._phase_cost_state(value)
        limits = value["config"].get("limits") or {}
        costs = self.cost_report(details="max_phase_cost_usd" in limits
                                 or any(phase.get("specialists") for phase in value["phases"]))
        details = costs.pop("details", None) if costs is not None else None
        value["cost_report"] = costs
        for phase in value["phases"]:
            phase["cost_summary"] = costs["phases"].get(str(phase["number"]), {"calls": 0}) if costs else None
        specialists_view.add_phase_evidence(value, self.repo, self.control_root,
                                           state.phase_cost_grants if state else {}, details)
        for phase in value["phases"]:
            if phase.get("specialists") and phase["attempts"] and phase["number"] != value["state"]["current_phase"]:
                phase["review"] = self.phase_review(phase["number"])
        specialists_view.add_cost_grant(value, state)
        value["jobs"] = [self._job_view(job) for job in self.jobs[-8:]]
        value["drafts_waiting"] = drafts_view.waiting(self.control_root)
        return value

    def cost_report(self, *, details: bool = False) -> dict[str, Any] | None:
        env = cli.environment()
        env["BUILDCTL_STATE_DIR"] = str(self.control_root)
        args = ["costs", "--json"]
        if details:
            args.append("--details")
        try:
            result = subprocess.run(self._command(args), text=True,
                                    capture_output=True, timeout=5, cwd=cli.working_directory(self.repo), env=env)
            if result.returncode == 0:
                return json.loads(result.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        return None

    def release_check(self) -> dict[str, str]:
        env = cli.environment()
        env["BUILDCTL_STATE_DIR"] = str(self.control_root)
        try:
            result = subprocess.run(self._command(["release-check", "--json"]), text=True,
                                    capture_output=True, timeout=5, cwd=cli.working_directory(self.repo), env=env)
            if result.returncode == 0:
                check = json.loads(result.stdout)
                if (isinstance(check, dict) and check.get("status") in ("passed", "failed", "stale", "none")
                        and isinstance(check.get("message"), str) and check["message"].strip()):
                    return {"aspect": "clear" if check["status"] == "passed" else "caution",
                            "message": check["message"]}
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        return {"aspect": "caution", "message": "Could not read the release check for this commit."}

    def trusted_sha(self, model: dict[str, Any]) -> str | None:
        """The commit trust init pinned: the anchor, even while it no longer verifies (stale trust).

        The build state's governance_sha refreshes only when an attempt starts, so a finished build
        would show the roadmap from before the operator's last trust init.
        """
        sha = (model.get("trust") or {}).get("governance_sha")
        if not sha:
            try:
                sha = json.loads((self.control_root / "trust.json").read_text()).get("governance_sha")
            except (OSError, ValueError):
                sha = None
        return sha or (model.get("state") or {}).get("governance_sha") or model["repo"].get("head_sha")

    def plan(self, sha: str | None) -> dict[str, Any]:
        """The roadmap in the operator's words, from the governed discovery documents at the trusted commit.

        buildctl-discover writes one plain outcome line under each phase in docs/ROADMAP.md, an
        instruction per checkpoint, and the decisions and accepted risks. Read-only; absent lines stay absent.
        """
        def show(path: str) -> str:
            if not sha:
                return ""
            result = subprocess.run(["git", "-C", str(self.repo), "show", f"{sha}:{path}"],
                                    capture_output=True, text=True)
            return result.stdout if result.returncode == 0 else ""
        plan = read_plan(show("docs/ROADMAP.md"), show("docs/DISCOVERY_DECISIONS.md"),
                         show("docs/DISCOVERY_RISKS.md"), sha)
        try:
            config = json.loads(show("build.yaml"))
        except ValueError:
            return plan
        self._plan_specialists(plan, config, show)
        return plan

    @staticmethod
    def _plan_specialists(plan: dict[str, Any], config: Any, read_brief: Callable[[str], str]) -> None:
        if not isinstance(config, dict) or not isinstance(config.get("specialists"), dict):
            return
        roster = []
        for name, entry in config["specialists"].items():
            if not isinstance(entry, dict) or not isinstance(entry.get("brief"), str):
                continue
            path = Path(entry["brief"])
            if path.parts[:2] == ("prompts", "specialists") and len(path.parts) > 2 and ".." not in path.parts:
                roster.append({**entry, "name": name, "brief_text": read_brief(str(path))})
        if roster:
            plan["specialists"] = roster

    def _working_brief(self, path: str) -> str:
        target = (self.repo / path).resolve()
        if self.repo in target.parents:
            try:
                return target.read_text(errors="replace")
            except OSError:
                pass
        return ""

    def _phase_cost_state(self, model: dict[str, Any]) -> BuildState | None:
        has_limit = "max_phase_cost_usd" in (model["config"]["limits"] or {})
        if not has_limit and (model.get("escalation") or {}).get("code") != PHASE_COST_LIMIT:
            return None
        try:
            state = StateStore(self.control_root).load()
        except RuntimeError:
            return None
        return state if state.generation == model["state"]["generation"] else None

    def audit(self, after: int = 0, limit: int = 500) -> list[dict[str, Any]]:
        return audit_events(self.control_root, after, limit)

    def phase_artifacts(self, phase: int) -> list[dict[str, Any]]:
        return _artifacts(self.control_root, phase)

    def phase_review(self, phase: int) -> dict[str, Any] | None:
        return _latest_review(self.control_root, phase)

    def read_artifact(self, path: str, limit: int = 200_000) -> str:
        """An artifact file, only from this build's artifacts directory."""
        root = (self.control_root / "artifacts").resolve()
        target = Path(path).resolve()
        if root not in target.parents:
            raise Refused("only files the agents wrote for this build can be read", 403)
        return target.read_text(errors="replace")[:limit]

    def documentation(self, phase: int) -> dict[str, Any]:
        """The Docs tab for one phase: the documenter's results, its gates and each file's diff. Read-only."""
        store = StateStore(self.control_root)
        state = store.load() if store.path.exists() else BuildState()
        config = None
        try:
            config = TrustStore(self.repo, self.control_root).config()
        except Exception:
            try:
                config = load_config(self.repo / "build.yaml")
            except Exception:
                config = None
        return documentation_detail(self.repo, self.control_root, state, phase, config)

    def drafts(self) -> dict[str, Any]:
        """Release drafts: every run, newest first, and the paid lever's conditions. Read-only."""
        return drafts_view.view(self.control_root, inspect(self.repo, self.control_root), self.repo,
                                self.draft_charges())

    def draft_charges(self) -> list[dict[str, Any]] | None:
        report = self.cost_report(details=True)
        return report["details"]["draft_charges"] if report is not None else None

    def draft_pull(self, action: str, *, draft: str = "", confirm: str = "", digest: str = "") -> Job:
        """Sign or discard a draft (records an event), or write a new run (paid, detached).

        Approving is the operator's read of the draft, so it is signed: the console sends the digest it
        rendered, and the operator types its prefix. A draft rewritten since is refused, not approved."""
        if action in {"approve", "discard"}:
            if not drafts_view.installed(self.repo):
                raise Refused("buildctl-drafts is not installed in the console's Python")
            known = {item["id"]: item for run in drafts_view.view(self.control_root, {}, self.repo)["runs"] for item in run["drafts"]}
            if draft not in known:
                raise Refused("that draft isn't there anymore. Reload and try again.", 404)
            if action == "approve":
                current = known[draft]["digest"]
                if digest != current:
                    raise Refused("the draft changed since you read it. Reload and read it again.")
                if confirm.strip().lower() != current[:drafts_view.DIGEST_PREFIX]:
                    raise Refused("what you typed doesn't match the draft's digest", 422)
            return self._run_drafts([action, draft], detached=False)
        if action != "make":
            raise Refused(f"unknown drafts action {action}", 400)
        lever = drafts_view.lever(inspect(self.repo, self.control_root), self.repo, self.draft_charges())
        if not lever["enabled"]:
            raise Refused("not available yet: " + "; ".join(item["label"] for item in lever["conditions"] if not item["held"]))
        milestone = confirm.strip().lower()
        if milestone not in lever["milestones"]:
            raise Refused("type the name of a completed milestone: " + ", ".join(lever["milestones"]), 422)
        argv = ["make", "--milestone", milestone, "--only", ",".join(lever["kinds"])]
        if self.demo:
            raise Refused("demo build: this would run `buildctl-drafts " + " ".join(argv) + "`", 403)
        return self._run_drafts(argv, detached=True)

    def _run_drafts(self, argv: list[str], *, detached: bool) -> Job:
        return self._run(argv, detached=detached, program="buildctl_drafts")

    def activity(self, phase: int, operation: str | None = None) -> dict[str, Any]:
        """What agents reported doing in a phase, and what buildctl saw. Read-only."""
        feed = evidence_activity(self.control_root, phase, operation)
        labels = {}
        for call in feed["operations"]:
            kind = (call.get("operation") or "").partition(":")[2].partition(":")[0]
            label = specialists_view.call_label(kind, [], [])
            if not label:
                continue
            path = self.control_root / "records" / f"phase-{phase}" / (call["id"] + ".jsonl")
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            header = _read_cached(str(path), stat.st_size, stat.st_mtime_ns)["header"]
            assignment = header.get("assignment")
            if assignment:
                label = specialists_view.reviewer_name(assignment)
            labels[call["id"]] = call["agent_label"] = label
        for row in feed["rows"]:
            if row["record"] in labels:
                row["agent_label"] = labels[row["record"]]
        return feed

    def activity_flags(self, phase: int) -> list[dict[str, Any]]:
        """Read the saved comparison for a phase that is no longer current."""
        path = self.control_root / "artifacts" / f"phase-{phase}" / "EVIDENCE_FLAGS.json"
        try:
            return json.loads(self.read_artifact(str(path)))["flags"]
        except (OSError, Refused, ValueError, KeyError):
            return []

    def record(self, phase: int, record: str, seq: int) -> list[dict[str, Any]]:
        """One row of a full record. The name selects a file; it is never treated as a path."""
        try:
            return record_lines(self.control_root, phase, record, seq)
        except EvidenceError as exc:
            raise Refused(str(exc), 404) from exc

    def trust_diff(self) -> dict[str, Any]:
        """What a trust init at HEAD would change, compared with the commit trusted now."""
        model = inspect(self.repo, self.control_root)
        trusted = model["trust"].get("governance_sha")
        head = model["repo"]["head_sha"]
        if not trusted or not head:
            return {"from": trusted, "to": head, "files": []}
        result = subprocess.run(["git", "-C", str(self.repo), "diff", "--numstat", trusted, head],
                                text=True, capture_output=True)
        files = []
        for line in result.stdout.splitlines():
            added, removed, path = line.split("\t", 2)
            files.append({"path": path, "added": added, "removed": removed})
        return {"from": trusted, "to": head, "files": files}

    def pull(self, action: str, *, generation: int, confirm: str = "", operation: str | None = None,
             answer: str | None = None, text: str = "") -> Job:
        model = inspect(self.repo, self.control_root)
        if action == "grant":
            specialists_view.add_cost_grant(model, self._phase_cost_state(model))
        candidates = [lever for lever in model["levers"] if lever["action"] == action
                      and (operation is None or operation in lever["argv"])]
        if not candidates:
            raise Refused(f"{action} isn't available right now")
        lever = candidates[0]
        if model["state"]["generation"] != generation:
            raise Refused("the build changed since you looked. Check the new state and try again.")
        if not lever["enabled"]:
            blocked = [item["label"] for item in lever["conditions"] if item["held"] is False]
            raise Refused("not available yet: " + "; ".join(blocked))
        expected = lever["confirm"]
        argv = list(lever["argv"])
        if expected and expected["kind"] == "phase_cost":
            amount = specialists_view.grant_amount(confirm)
            if amount is None:
                raise Refused("enter a dollar amount greater than zero", 422)
            argv.append(str(amount))
        elif expected:
            value = str(expected["value"])
            want = value[:expected["length"]] if expected["length"] else value
            if confirm.strip().lower() != want.lower():
                raise Refused("what you typed doesn't match", 422)
        if action == "decide":
            # The ruling is the operator's, so it travels with the pull rather than in the lever.
            if answer not in OPERATOR_ANSWERS:
                raise Refused("choose an answer: the finding stands, the code stands, or your own ruling", 422)
            if answer == "own" and not text.strip():
                raise Refused("write your ruling", 422)
            argv += ["--answer", answer] + (["--text", text.strip()] if text.strip() else [])
        if self.demo and (lever["spends"] or lever["detached"] or action in {"trust", "isolation", "auth"}):
            raise Refused("demo build: this would run `buildctl " + " ".join(_display(argv)) + "`", 403)
        return self._run(argv, detached=lever["detached"])

    def _command(self, argv: list[str], program: str = "buildctl") -> list[str]:
        return cli.command(self.repo, argv, program)

    def _environment(self, argv: list[str], program: str) -> dict[str, str]:
        credentials = set()
        try:
            if program == "buildctl" and argv[:1] == ["auth"]:
                config = load_config(self.repo / "build.yaml")
            elif program == "buildctl_drafts":
                config = DraftTrustStore(self.repo, self.control_root).config()
            else:
                config = TrustStore(self.repo, self.control_root).config()
            roles = config["roles"]
            if program == "buildctl_drafts":
                roles = {"reviewer": roles["reviewer"]}
            credentials = {name for role in roles.values() for name in role.get("credential_env", [])}
        except (ConfigurationError, TrustError, OSError, KeyError, ValueError):
            # Let the CLI report a missing or invalid configuration.
            pass
        environment = cli.environment(credentials)
        environment["BUILDCTL_STATE_DIR"] = str(self.control_root)
        return environment

    def _run(self, argv: list[str], *, detached: bool, program: str = "buildctl") -> Job:
        identity = hashlib.sha256(f"{time.time()}{argv}".encode()).hexdigest()[:10]
        log_dir = Path(tempfile.gettempdir()) / "buildctl-ui"
        log_dir.mkdir(exist_ok=True, mode=0o700)
        log = log_dir / f"{identity}.log"
        command = self._command(argv, program)
        options = {"cwd": cli.working_directory(self.repo), "env": self._environment(argv, program)}
        if detached:
            # A new session: the run outlives the console, and closing the console never signals it.
            with log.open("w") as stream:
                process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT,
                                           stdin=subprocess.DEVNULL, start_new_session=True, **options)
            job = Job(identity, argv, process.pid, str(log), time.time(), True, program=program)
        else:
            result = subprocess.run(command, text=True, capture_output=True, timeout=600, **options)
            output = (result.stdout + result.stderr).strip()
            log.write_text(output)
            job = Job(identity, argv, 0, str(log), time.time(), False, result.returncode, output, program=program)
        self.jobs.append(job)
        return job

    def _job_view(self, job: Job) -> dict[str, Any]:
        if job.detached and job.returncode is None:
            try:
                finished, status = os.waitpid(job.pid, os.WNOHANG)
                if finished:
                    job.returncode = os.waitstatus_to_exitcode(status)
            except ChildProcessError:
                job.returncode = job.returncode if job.returncode is not None else -1
            try:
                job.output = Path(job.log).read_text(errors="replace")[-4000:]
            except OSError:
                pass
        return {"id": job.id, "command": job.program.replace("_", "-") + " " + " ".join(_display(job.argv)), "pid": job.pid,
                "detached": job.detached, "returncode": job.returncode, "output": job.output[-4000:],
                "started_at": job.started_at}


def _display(argv: list[str]) -> list[str]:
    """The command as the operator would type it, with secrets shortened."""
    shown = []
    for index, item in enumerate(argv):
        previous = argv[index - 1] if index else ""
        if previous == "--nonce" and item:
            item = item[:8] + "…"
        elif previous == "--text" and len(item) > 60:
            item = item[:60] + "…"
        shown.append(item)
    return shown


def dumps(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, default=str).encode()
