from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .supervisor.agents import (AgentError, FORMAT_RETRYABLE_SUFFIXES, RoleRunner, load_structured,
                                operation_output_path)
from .supervisor.auth import AuthPreflight, AuthenticationRequired, HostAuthUnsupported, validate_codex_auth
from .supervisor.gate_failures import failure_detail, same_failures
from .supervisor.budget import (PHASE_COST_LIMIT, BudgetLedger, LimitExceeded, PhaseCostExceeded,
                                configured_cost, valid_amount)
from .supervisor.claude import ClaudeAdapter
from .supervisor.codex import CodexAdapter
from .supervisor.cost_report import cost_notices, cost_report, print_costs
from .supervisor.debate import (OPERATOR_ANSWERS, DebateAdapter, DebateRequiresHuman, debate_mode, max_turns, operator_result,
                                outcome as debate_outcome, side_for_turn, transcript_entry, turn_prompt,
                                validate_debate_result, validate_turn, write_adr)
from .supervisor.evidence import (EvidenceBranch, EvidenceError, EvidenceStore, NO_RECEIPT, RecordIncomplete,
                                  build_manifest, discrepancies, phase_records, prune_records, recording_enabled,
                                  show as evidence_show, unclosed_records, verify as evidence_verify)
from .supervisor.inspect import audit_events, explain, inspect as inspect_build
from .supervisor.gates import (GateResult, MechanicalGates, hidden_python_problem, node_tool_problem, uses_product_python,
                               write_gate_result)
from .supervisor.generated import STOP_CODE as GENERATED_FILE_MISMATCH
from .supervisor.heartbeat import Heartbeat
from .supervisor.git import Delta, GitManager, GitSafetyError, path_allowed
from .supervisor.isolation import (FakeIsolationBackend, IsolationBackend, IsolationContext,
                                   IsolationError, RoleTempError, conformance_record, production_backend,
                                   require_fresh_conformance, verify_backend)
from .supervisor.phases import ConfigurationError, Phase, load_config, phases_from, resolve_until, same_cli_note
from .supervisor.review import (NON_BLOCKING_FINDING_STATUSES, OPERATOR_ACCEPTED_STATUS,
                               REBUILT_COVERAGE_DISPOSITION, SEVERITY,
                                ReviewValidationError, accumulate_findings,
                                open_finding_obligations, operator_rulings, realign_findings_to_delta,
                                reduce_review, strategic_findings, validate_review)
from .supervisor.review_routing import coverage_gaps, review_outline, route_review
from .supervisor.implement_brief import OPERATION_PREFIX, brief_names, brief_result, run_brief
from .supervisor.combining_review import combine_reviews
from .supervisor.specialist_review import (ReviewAssignment, accept_reports, assignment_receipts, assignments,
                                           carry_review, read_routing, routing_path, write_routing)
from .supervisor import documentation, lesson_drafting, levers, project_history, requests, skills
from .supervisor import ruling_lessons
from .supervisor.lesson_calls import lesson_calls
from .supervisor.lesson_layout import draft_settings
from .supervisor.lesson_pin import require_lesson_pin
from .supervisor.documentation import DocumenterAdapter
from .supervisor.operations import PaidOperation
from .supervisor.safety import digest_file, purge_ephemeral_artifacts, redact
from .supervisor.state import (ApprovalRequirement, BuildState, DebateDecision, ExtraAttemptGrant, Operation,
                               StateConflict, StateStore, SupervisorLocked, now, request_scope)
from .supervisor.trust import TrustError, TrustStore
from .supervisor.usage import UsageLog


# Bounded length for redacted provider diagnostics persisted to trusted state.
DIAGNOSTIC_LIMIT = 800
# The sandbox couldn't start a check. The machine needs fixing; fix rounds can't help.
GATE_ENVIRONMENT_FAILURE = "GATE_ENVIRONMENT_FAILURE"


class HumanEscalation(RuntimeError):
    pass


class ReviewCallStopped(RuntimeError):
    pass


def _defer_review_stop(state: BuildState, code: str, detail: str) -> None:
    raise ReviewCallStopped(code, detail)


def control_root_for(repo: Path) -> Path:
    override = os.environ.get("BUILDCTL_STATE_DIR")
    if override:
        return Path(override).resolve()
    xdg = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    identity = hashlib.sha256(str(repo.resolve()).encode()).hexdigest()[:16]
    return xdg / "buildctl" / identity


def record_repository(control_root: Path, repo: Path) -> None:
    """Name the repository this state folder belongs to, for the fleet view.

    The folder is named by a hash of the repository's real path and recorded nothing else, so a
    console listing every build on the machine could not say whose state it was reading. Written
    at bootstrap and trust init; a folder without one still loads everywhere.
    """
    control_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    record = {"path": str(repo.resolve()), "recorded_at": datetime.now(timezone.utc).isoformat()}
    temporary = control_root / "repo.json.tmp"
    temporary.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, control_root / "repo.json")


class Supervisor:
    evidence: EvidenceStore | None = None
    _heartbeat: Heartbeat | None = None
    _history_home: Path | None = None

    def __init__(self, root: Path, *, dry_run: bool = False, runner: Any = subprocess.run,
                 backend: IsolationBackend | None = None, control_root: Path | None = None,
                 trusted: bool = True):
        self.root = root.resolve()
        self.control_root = (control_root or control_root_for(root)).resolve()
        self.store = StateStore(self.control_root)
        self._history_home = (self.control_root if control_root or os.environ.get("BUILDCTL_STATE_DIR")
                              else self.control_root.parent)
        self.trust = TrustStore(self.root, self.control_root, runner)
        self.dry_run = dry_run
        if dry_run or not trusted:
            self.config = load_config(self.root / "build.yaml")
            self.snapshot = self.root
            self.anchor = {"governance_sha": "DRY_RUN", "snapshot_digest": "DRY_RUN"}
            self.backend = backend or FakeIsolationBackend()
        else:
            self.anchor = self.trust.load()
            self.config = self.trust.config()
            self.config["_trusted_executables"] = self.anchor.get("executables", {})
            self.snapshot = self.trust.snapshot
            self.backend = backend or production_backend()
            if isinstance(self.backend, FakeIsolationBackend):
                raise IsolationError("test-only isolation backend is forbidden for autonomous execution")
        self.phases = phases_from(self.config, self.snapshot)
        # Skills are copied into each agent call from here: the trusted snapshot, never the worktree.
        self.config["_skills_root"] = str(self.snapshot)
        self.config["_skill_modes"] = self.anchor.get("skill_modes", {})
        self.git = GitManager(self.root, self.config, runner)
        self.budget = BudgetLedger(self.control_root, self.config["limits"]["max_daily_cost_usd"])
        self.usage = UsageLog(self.budget)
        self.runner = runner
        self.evidence = EvidenceStore(self.control_root) if recording_enabled(self.config) else None

    def bootstrap(self) -> None:
        if self.dry_run:
            return
        problem = self._gate_tool_problem()
        if problem:
            raise RuntimeError(f"can't run: {problem}")
        if (self.root / ".build/state.json").exists():
            raise TrustError("legacy in-repository state detected; explicit migration/discard is required")
        require_fresh_conformance(self.control_root, self.backend, self.anchor["snapshot_digest"])
        record_repository(self.control_root, self.root)
        with self.store.lock():
            if not self.store.path.exists():
                state = BuildState(governance_sha=self.anchor["governance_sha"],
                                   snapshot_digest=self.anchor["snapshot_digest"],
                                   isolation_backend=self.backend.name)
                self.store.save(state)

    def status(self) -> dict[str, Any]:
        state = self.store.load()
        phase = state.current_phase
        if phase is None:
            phase = next((item.number for item in self.phases if item.number not in state.completed_phases), None)
        cost_status = {}
        if phase is not None:
            spent = self.budget.phase_spend(phase)
            cost_status = {"phase_cost_phase": phase, "phase_cost_usd": float(spent)}
            limit = self._phase_cost_limit(state, phase)
            if limit is not None:
                cost_status["phase_cost_remaining_usd"] = float(max(Decimal(0), limit - spent))
            if state.current_phase == phase:
                attempt = state.phase_attempts.get(str(phase), 0)
                review = state.semantic_review_attempts.get(str(phase), 0)
                directory = self.control_root / "artifacts" / f"phase-{phase}"
                for number in (review + 1, review):
                    routing = read_routing(routing_path(directory, attempt, number))
                    if "review_estimate_usd" in routing:
                        cost_status["review_estimate_usd"] = routing["review_estimate_usd"]
                        cost_status["review_estimate_attempt"] = number
                        break
        return {"status": state.status, "generation": state.generation,
                "current_phase": state.current_phase, "phase_step": state.phase_step,
                "completed_phases": state.completed_phases, "escalation_code": state.escalation_code,
                "escalation_detail": state.escalation_detail,
                "pending_approval": vars(state.pending_approval) if state.pending_approval else None,
                "extra_attempt_grant": vars(state.extra_attempt_grant) if state.extra_attempt_grant else None,
                "pending_debate": vars(state.pending_debate) if state.pending_debate else None,
                "unknown_operations": [key for key, value in state.operations.items() if value.status == "unknown"],
                "daily_cost_usd": self.budget.spent_today(), **cost_status,
                "cost_notices": cost_notices(self.control_root, self.budget._entries(),
                                             self.config.get("operation_cost_usd", {}))}

    def pause(self) -> None:
        with self.store.lock():
            state = self.store.load()
            if not levers.can_pause(state):
                raise RuntimeError(f"can't pause: {levers.status_words(state)}")
            state.status = "paused"
            self.store.event(state, "paused")

    def resume(self) -> None:
        with self.store.lock():
            state = self.store.load()
            require_lesson_pin(self.store.directory, getattr(self, "anchor", {}))
            if not levers.can_resume(state):
                raise RuntimeError(f"can't resume: {levers.status_words(state)}")
            state.status = "idle"
            self.store.event(state, "resumed")

    def retry(self, authorize_extra_attempt: bool = False, nonce: str | None = None,
              extra_cost_usd: float | None = None) -> None:
        with self.store.lock():
            state = self.store.load()
            cost_stop = state.escalation_code == PHASE_COST_LIMIT
            if extra_cost_usd is not None and not cost_stop:
                raise RuntimeError("--extra-phase-cost-usd needs a phase that stopped at its spending limit")
            if state.pending_approval and levers.is_stopped(state) and state.escalation_code == "CHECKPOINT_REQUIRED" \
                    and levers.checkpoint_is_stale(state, self.git.tree_hash()):
                self._reissue_checkpoint(state)
                return
            if not levers.is_stopped(state) or state.pending_approval:
                raise RuntimeError("retry only works on a build that stopped on a failure; a checkpoint that still "
                                   "matches the files needs approve")
            if levers.unknown_operations(state):
                raise RuntimeError("an agent call may or may not have finished; settle it with reconcile "
                                   "(keep its output, or run it again) before retrying")
            if cost_stop:
                if not valid_amount(extra_cost_usd) or extra_cost_usd == 0:
                    raise RuntimeError("allow more spending with retry --extra-phase-cost-usd <amount> --nonce <n>")
                if authorize_extra_attempt:
                    raise RuntimeError("use --extra-phase-cost-usd for this stop")
            if cost_stop or levers.is_ceiling(state):
                if not cost_stop and not authorize_extra_attempt:
                    raise RuntimeError("allow one extra try with retry --authorize-extra-attempt")
                grant = state.extra_attempt_grant
                if (not levers.grant_matches(state) or not nonce
                        or not secrets.compare_digest(grant.nonce, nonce)):
                    name = "spending grant" if cost_stop else "extra try"
                    raise RuntimeError(f"the {name} doesn't match this stop. Read status for the current nonce.")
                grant.authorized = True
                if cost_stop:
                    state.phase_cost_grants.setdefault(str(grant.phase), []).append(extra_cost_usd)
                    grant.consumed = True
                if state.escalation_code == "MAX_CONSECUTIVE_FAILURES_EXHAUSTED":
                    # Every other ceiling is a per-operation budget checked at a call site
                    # that can spend the grant. This one is a running total with no such
                    # site, so it is settled here: the human intervening has broken the
                    # streak, and the grant is spent rather than left dangling. Without
                    # this the next escalation of any kind is rewritten to this code again
                    # and the build can never leave the wall.
                    state.consecutive_failures = 0
                    grant.consumed = True
            if state.phase_step != "committed":
                self._record_stopped_history(state)
            state.status = "idle"
            state.escalation_code = state.escalation_detail = None
            # A retry has to run as a *new* attempt. `_run_phase` stamps the attempt number and
            # the wall-clock deadline only when it sees a phase it is not already running, and
            # operation ids embed that attempt number — so leaving the active phase identity in
            # place made the retry inherit the expired deadline and replay the previous
            # attempt's completed operations instead of re-running them. Releasing the identity
            # puts the next run back on the normal new-attempt path, which increments the
            # attempt exactly once and stamps a fresh deadline. The attempt is deliberately not
            # incremented here: it belongs to the run that actually starts.
            retried_phase = state.current_phase
            if state.phase_step == "committed":
                # The phase already produced a commit; it must resume at publication rather
                # than rebuild, so only the expired deadline is refreshed.
                state.deadline_at = self._phase_deadline()
            else:
                state.current_phase, state.phase_step, state.workspace = None, "pending", None
                state.deadline_at = None
                # A fresh attempt rebuilds the code, so a debate about the old code is moot.
                state.pending_debate = None
                self._release_phase_baseline(retried_phase)
            self.store.event(state, "retry_authorized", extra_attempt=authorize_extra_attempt,
                             phase=retried_phase,
                             **({"extra_phase_cost_usd": extra_cost_usd} if cost_stop else {}))

    def _reissue_checkpoint(self, state: BuildState) -> None:
        """Re-bind a checkpoint whose repository moved under it, so it can be signed.

        An approval is bound to the tree it was issued on. An operator commit while it waited
        (replcrm's SystemModstamp fix during a checkpoint) used to leave `approve` refused with no
        lever to issue a new one. The checkpoint itself is unchanged: same phase, same attempt, same
        thing to sign. Only its binding moves to the tree as it is now, with a new nonce, and the
        operator signs again having seen what changed. A before-phase checkpoint has no work behind
        it yet, so it also takes the current trust anchor; a merge checkpoint keeps the governance
        the phase was built and reviewed under.
        """
        levers.reissue_checkpoint(self.store, state, self.git.tree_hash(), getattr(self, "anchor", None))

    def reject(self, number: int, reason: str = "") -> None:
        """Discard a committed phase that has not been integrated, and let a fresh attempt redo it.

        Once a phase reached `committed`, `retry` only replayed publication, and a merge refused as
        "main has commits that build/phase-N does not" looped forever (wyrit phases 6 and 13). The
        phase branch is renamed, not deleted, so its commit and the receipt that names it stay
        verifiable. The next run starts a new attempt from the integration branch as it is now.
        """
        with self.store.lock():
            state = self.store.load()
            if state.status == "running":
                raise RuntimeError("reject needs the build stopped, not running")
            if state.current_phase != number or state.phase_step != "committed":
                raise RuntimeError(f"phase {number} is not a committed phase waiting to merge; "
                                   "for a completed phase use reopen, for a failed one use retry")
            if self.config["git"].get("push"):
                # The branch may already be on the remote, with a pull request, and the next
                # attempt's push of the same name would be refused there.
                raise RuntimeError("reject is not available when git.push is on; close the pull request "
                                   "and delete the remote branch by hand, then reopen")
            branch = state.active_branch or f"build/phase-{number}"
            integration = self.git.integration_branch()
            commit = self.git._git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", check=False).stdout.strip()
            if commit and self.git._git("merge-base", "--is-ancestor", commit, f"refs/heads/{integration}",
                                        check=False).returncode == 0:
                raise RuntimeError(f"{branch} is already on {integration}; use reopen after it completes")
            if self.git._git("status", "--porcelain=v1", "--untracked-files=all").stdout.strip():
                raise RuntimeError("the repository has uncommitted changes; commit or remove them, then reject")
            # The commit step leaves the repository on the phase branch. Step off it first, so the
            # next attempt's base is the integration branch, not the work being rejected.
            current = self.git._git("symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
            if current != integration:
                self.git._git("switch", integration)
            attempt = state.phase_attempts.get(str(number), 0)
            archived = f"build/phase-{number}-rejected-{attempt}"
            if commit:
                self.git._git("branch", "-m", branch, archived)
            self._record_stopped_history(state)
            state.pending_approval = None
            state.pending_debate = None
            state.current_phase, state.phase_step, state.workspace, state.active_branch = None, "pending", None, None
            state.deadline_at = None
            state.status = "idle"
            state.escalation_code = state.escalation_detail = None
            grant = state.extra_attempt_grant
            if grant and grant.phase == number:
                state.extra_attempt_grant = None
            self._release_phase_baseline(number)
            self.store.event(state, "phase_rejected", phase=number, attempt=attempt,
                             archived_branch=archived if commit else None, commit=commit or None,
                             reason=redact(reason, limit=500))

    def reopen(self, number: int) -> None:
        """Take a phase back out of `completed_phases`, so a fresh attempt can redo it.

        For a phase recorded as complete that was not: before buildctl acted on the
        implementer's reported status, a `blocked` result was reviewed, merged and counted as
        done. Nothing is reverted: the earlier commit stays in history, and the next attempt
        starts from the current integration branch. Attempt numbers keep counting, because
        operation ids embed them; the per-attempt remediation, review and debate counters
        reset, since they measured work on the scope being reopened.
        """
        with self.store.lock():
            state = self.store.load()
            if state.status not in {"idle", "complete"} or state.current_phase is not None:
                raise RuntimeError(f"reopen needs a build that is ready or finished; {levers.status_words(state)}")
            if number not in state.completed_phases:
                raise RuntimeError(f"phase {number} is not complete")
            later = sorted(n for n in state.completed_phases if n > number)
            if later:
                raise RuntimeError(f"phase {number} has later complete phases {later}; reopen those first")
            key = str(number)
            state.completed_phases.remove(number)
            for counters in (state.remediation_attempts, state.semantic_review_attempts,
                             state.review_format_attempts, state.debate_attempts,
                             state.documentation_attempts):
                counters.pop(key, None)
            state.status = "idle"
            state.escalation_code = state.escalation_detail = None
            self._release_phase_baseline(number)
            self.store.event(state, "phase_reopened", phase=number,
                             note="nothing reverted; the next attempt starts from the integration branch")

    def reconcile(self, operation_id: str, action: str) -> None:
        with self.store.lock():
            state = self.store.load()
            operation = state.operations.get(operation_id)
            if not operation or operation.status != "unknown":
                raise RuntimeError("that agent call isn't unfinished, so there is nothing to settle")
            if action == "accept-output":
                trusted = Path(operation.output_path) if operation.output_path else None
                untrusted = Path(operation.untrusted_output_path) if operation.untrusted_output_path else None
                if trusted and not trusted.is_file() and untrusted and untrusted.is_file():
                    value = load_structured(untrusted, operation.kind.upper())
                    if operation.kind.startswith(OPERATION_PREFIX):
                        phase = next(phase for phase in self.phases if phase.number == operation.phase)
                        index = int(operation.kind.removeprefix(OPERATION_PREFIX)) - 1
                        name = brief_names(phase, self.config["specialists"])[index]
                        value = brief_result(name, value)
                    trusted.parent.mkdir(parents=True, exist_ok=True)
                    trusted.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
                if not trusted or not trusted.is_file():
                    raise RuntimeError("that agent call left no output to keep")
                operation.output_digest = digest_file(trusted)
                operation.status = "completed"
                operation.completed_at = now()
            elif action == "authorize-retry":
                operation.status = "failed"
                operation.detail_code = "HUMAN_AUTHORIZED_RETRY"
            else:
                raise RuntimeError("reconcile --action must be accept-output or authorize-retry")
            state.status = "idle"
            state.escalation_code = state.escalation_detail = None
            self.store.event(state, "operation_reconciled", operation=operation_id, action=action)

    def approve(self, nonce: str) -> None:
        with self.store.lock():
            state = self.store.load()
            requirement = state.pending_approval
            if not requirement or not secrets.compare_digest(requirement.nonce, nonce):
                raise RuntimeError("this approval's nonce doesn't match the waiting checkpoint; reload and approve again")
            if not levers.approval_is_current(state):
                raise RuntimeError("this approval is stale: the build changed after the checkpoint was set; reload and approve again")
            if not levers.approval_scope_holds(state, self.git.tree_hash()):
                raise RuntimeError("the checkpoint no longer matches the files or the phase attempt; run retry to point it at "
                                   "the current files, then approve")
            state.pending_approval = None
            state.status = "idle"
            state.escalation_code = state.escalation_detail = None
            self.store.event(state, "checkpoint_approved", scope=vars(requirement))

    def _await_interactive_decision(self, state: BuildState, phase: Phase, request_path: Path) -> None:
        """Record an interactive arbiter's request as a decision the operator can make in the console."""
        try:
            request = json.loads(request_path.read_text())
        except (OSError, ValueError):
            return  # no readable request: the stop still names the file, and a hand-written result works
        findings = [str(item.get("id")) for item in request.get("findings", []) if isinstance(item, dict)]
        state.pending_debate = DebateDecision(
            phase.number, state.phase_attempts[str(phase.number)], state.debate_attempts.get(str(phase.number), 0),
            findings, str(request.get("evidence_digest", "")), state.base_sha or "", state.governance_sha or "",
            state.generation, secrets.token_hex(16), interactive=True)

    def decide_debate(self, answer: str, text: str, nonce: str) -> None:
        """The operator settles a debate the agents could not. The same attempt resumes with it."""
        with self.store.lock():
            state = self.store.load()
            pending = state.pending_debate
            if not levers.is_awaiting_decision(state):
                raise RuntimeError("no debate is waiting for your decision")
            if not secrets.compare_digest(pending.nonce, nonce):
                raise RuntimeError("this decision's nonce doesn't match the waiting debate; reload and decide again")
            if not levers.decision_is_current(state):
                raise RuntimeError("this decision is stale: the build changed after the debate stopped; reload and decide again")
            history_note = text
            text = redact(text, limit=len(text))[:4000]
            operator_result(answer, text, [])  # refuses an unknown answer, or "own" with no text
            if pending.interactive:
                # Answer the request the way an outside arbiter would: write its result file. The
                # same attempt then consumes it on the next start, so nothing is rebuilt.
                request_path = self.control_root / "artifacts" / f"phase-{pending.phase}" / "DEBATE_REQUEST.json"
                request = json.loads(request_path.read_text())
                findings = [item for item in request.get("findings", []) if isinstance(item, dict)]
                result = operator_result(answer, text, findings)
                validate_debate_result(result)
                output = Path(request["output_path"])
                if output.exists():
                    raise RuntimeError(f"a debate result is already written at {output}; run retry to use it, "
                                       "or delete it to decide here")
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(result, indent=2) + "\n")
                state.pending_debate = None
            else:
                pending.answer, pending.text = answer, text
            project_history.capture_debate(state.phase_history, pending.debate, operator_answer=answer,
                                           operator_note=history_note)
            state.status = "idle"
            state.escalation_code = state.escalation_detail = None
            # The wait was yours, not the phase's: the attempt resumes with its full time.
            state.deadline_at = self._phase_deadline()
            if not pending.interactive:
                findings = [item for item in state.findings.values() if item.get("id") in pending.finding_ids]
            project_history.capture_dismissals(state.phase_history, operator_result(answer, text, findings), findings)
            self.store.event(state, "debate_decided", phase=pending.phase, debate=pending.debate, answer=answer)
            try:
                ruling_lessons.queue(self, state, pending, answer, text, findings)
            except Exception as exc:
                print("Could not save the ruling lesson. The debate decision was recorded.", file=sys.stderr)
                self.store.event(state, "ruling_lesson_failed", phase=pending.phase, debate=pending.debate,
                                 error_type=type(exc).__name__)

    def _gate_commands(self) -> list:
        commands = [argv for phase in self.phases for argv in phase.commands]
        commands.extend(entry["command"] for entry in self.config.get("generated", []))
        return commands

    def _hidden_python_problem(self) -> str | None:
        """Refuse before any paid call when checks need a Python the sandbox hides."""
        return hidden_python_problem() if uses_product_python(self._gate_commands()) else None

    def _gate_tool_problem(self) -> str | None:
        return self._hidden_python_problem() or node_tool_problem(self._gate_commands())

    def run(self, until: int | None = None, only: int | None = None) -> None:
        if self.dry_run:
            raise RuntimeError("dry-run does not execute phases")
        with self.store.lock():
            state = self.store.load()
            require_lesson_pin(self.store.directory, getattr(self, "anchor", {}))
            if self.store.recover_stale_run(state):
                self._record_terminal_history(state)
                raise HumanEscalation(state.escalation_code or "STALE_RUN")
            if state.status in levers.UNRUNNABLE_STATUSES:
                raise RuntimeError(f"can't run: {levers.status_words(state)}")
            selected = [p for p in self.phases if p.number not in state.completed_phases]
            if only is not None:
                selected = [p for p in self.phases if p.number == only]
                if not selected:
                    raise RuntimeError(f"unknown phase: {only}")
                if only in state.completed_phases:
                    # Re-running would build a second attempt on top of the accepted one and
                    # count the phase twice.
                    raise RuntimeError(f"phase {only} is already complete")
            if until is not None:
                selected = [p for p in selected if p.number <= until]
            state.status = "running"
            state.started_at = state.started_at or now()
            self.store.save(state, expected_generation=state.generation)
            with Heartbeat(self.store.directory, state.current_phase) as heartbeat:
                self._heartbeat = heartbeat
                try:
                    self._run_selected(state, selected)
                finally:
                    self._heartbeat = None

    def _run_selected(self, state: BuildState, selected: list[Phase]) -> None:
        try:
            for phase in selected:
                self._run_phase(state, phase)
            done = {phase.number for phase in self.phases} <= set(state.completed_phases)
            state.status = "complete" if done else "idle"
            self.store.save(state, expected_generation=state.generation)
        except HumanEscalation:
            raise
        except Exception as exc:
            state.status = "failed"
            state.escalation_code = "UNEXPECTED_FAILURE"
            state.escalation_detail = redact(str(exc), limit=500)
            if state.current_phase is not None:
                state.last_failure = {"phase": state.current_phase,
                                      "attempt": state.phase_attempts.get(str(state.current_phase)),
                                      "code": state.escalation_code, "detail": state.escalation_detail}
            self.store.event(state, "phase_failed", code=state.escalation_code)
            self._record_terminal_history(state)
            raise

    def _heartbeat_step(self, phase: int, step: str) -> None:
        if self._heartbeat is not None:
            self._heartbeat.step(phase, step)

    @staticmethod
    def _prior_failure(state: BuildState, phase: Phase) -> str | None:
        """The previous attempt's failure for this phase, as text for the next implementer."""
        failure = state.last_failure
        if not failure or failure.get("phase") != phase.number:
            return None
        return (f"Attempt {failure.get('attempt')} of this phase failed with {failure.get('code')}: "
                f"{redact(str(failure.get('detail') or ''), limit=500)}")

    def _run_phase(self, state: BuildState, phase: Phase) -> None:
        self._heartbeat_step(phase.number, "prepare")
        key = str(phase.number)
        if state.current_phase != phase.number:
            state.current_phase, state.phase_step = phase.number, "pending"
            state.phase_attempts[key] = state.phase_attempts.get(key, 0) + 1
            state.phase_history = {"started_at": now()}
            state.base_sha = self.git.current_sha()
            # Bind the attempt to the trust anchor it actually runs under. Set only at bootstrap,
            # these named the setup-time commit on every later checkpoint, review and receipt
            # after `trust init` moved the anchor. Refreshed only here, so one attempt never
            # mixes two governance revisions.
            anchor = getattr(self, "anchor", None)
            if anchor:
                state.governance_sha = anchor["governance_sha"]
                state.snapshot_digest = anchor["snapshot_digest"]
            state.deadline_at = self._phase_deadline()
            # Remediation laps measure one attempt's code; a new attempt rebuilds from the base,
            # so it gets its own. Carried over, the count left a retried phase at its ceiling
            # before its first review, and the first REMEDIATE stopped it again. Attempts stay
            # bounded by max_phase_attempts, and every retry past a ceiling still needs a grant.
            state.remediation_attempts.pop(key, None)
            state.documentation_attempts.pop(key, None)  # the same, for documenter passes
            # A new attempt clones afresh, so it needs a fresh baseline. `retry` released it, but
            # `reopen` did not: Phase 1 reopened on a newer base compared its delta against the
            # first attempt's tree, and a governance edit to CI showed up as an agent change.
            # Releasing here covers every path into a new attempt.
            self._release_phase_baseline(phase.number)
            grant = state.extra_attempt_grant
            if (grant and grant.phase == phase.number
                    and grant.ceiling_code in {"REMEDIATION_ATTEMPTS_EXHAUSTED", "DOCUMENTATION_ATTEMPTS_EXHAUSTED",
                                               levers.REMEDIATION_NO_PROGRESS}
                    and grant.authorized and not grant.consumed):
                grant.consumed = True  # the fresh count is the pass it bought
            self.store.event(state, "phase_started", phase=phase.number, attempt=state.phase_attempts[key])
        if state.phase_attempts[key] > self.config["limits"]["max_phase_attempts"]:
            self._ceiling_reached(state, phase, "PHASE_ATTEMPTS_EXHAUSTED", "the limit on tries for this phase")
        if state.phase_step == "committed":
            self._seal_evidence(state, phase)  # A crash between commit and seal lands here.
            if phase.merge_policy == "human" and not self._approval_recorded(state, phase, f"merge-phase-{phase.number}"):
                self._require_approval(state, phase, f"merge-phase-{phase.number}")
            self._finish_phase(state, phase, state.active_branch or f"build/phase-{phase.number}")
            return
        if not state.workspace:
            # No work has started yet: bind the attempt to the repository, the trust anchor and the
            # clock as they are now. These used to be stamped once, when the phase became current,
            # before its checkpoint waited for a human. ReplCRM waited six hours at a checkpoint and
            # died PHASE_DEADLINE_EXCEEDED the moment it was approved; MCPxy fixed a brief at its
            # checkpoint and failed "repository moved from pinned base SHA". Refreshing governance
            # before the checkpoint check also means an approval given under an earlier trust
            # anchor no longer counts, so a re-trust asks for a fresh signature.
            self._bind_attempt(state)
        self._checkpoint(state, phase)
        if not state.workspace:
            workspace = Path(tempfile.mkdtemp(prefix=f"buildctl-phase-{phase.number}-")) / "workspace"
            self.git.create_isolated_clone(state.base_sha or "", workspace)
            self.git.prepare_agent_workspace(workspace)
            state.workspace = str(workspace)
            state.phase_step = "clone_completed"
            self.store.event(state, "clone_completed", workspace=str(workspace))
        workspace = Path(state.workspace)
        baseline_path = self.control_root / f"phase-{phase.number}-baseline.json"
        if not baseline_path.exists():
            baseline_path.write_text(json.dumps(self.git.manifest(workspace), sort_keys=True))
        baseline = json.loads(baseline_path.read_text())
        if any(":" not in entry for entry in baseline.values()):
            baseline = self.git.baseline_modes(baseline, state.base_sha or "")
        context = IsolationContext("implementer", workspace, self.control_root, self.root)
        role_runner = RoleRunner(self.config, self.backend, context, self.runner, self.evidence,
                                 usage=getattr(self, "usage", None))
        role_runner.lesson_attempt = state.phase_attempts[key]
        codex, claude = CodexAdapter(role_runner, self.snapshot), ClaudeAdapter(role_runner, self.snapshot)

        def changed_paths():
            current = self.git.manifest(workspace)
            return (path for path in baseline.keys() | current.keys()
                    if baseline.get(path) != current.get(path) and path_allowed(path, phase.allowed_paths))

        codex.changed_paths = changed_paths
        debate = DebateAdapter(role_runner, self.snapshot, self.config)
        documenter = DocumenterAdapter(role_runner, self.snapshot)
        paths = self._paths(phase)
        briefs = self._implementer_briefs(state, phase, role_runner, paths["result"].parent)
        phase_result = self._implementer_result(state, self._agent_operation(
            state, phase, "implement", PaidOperation.IMPLEMENTATION, paths["result"],
            lambda timeout, pf=self._prior_failure(state, phase): codex.implement(
                phase, paths["result"], timeout, prior_failure=pf, briefs=briefs)))
        phase_result = self._implementer_result(state, self._consume_interactive_debate_if_ready(
            state, phase, codex, workspace, paths, phase_result))
        phase_result = self._implementer_result(state, self._consume_debate_decision(
            state, phase, codex, workspace, paths, phase_result))
        generated_entries = self.config.get("generated", [])
        gate_runner = MechanicalGates(
            workspace, self.control_root, self.root, self.backend, self.runner,
            python=self.config.get("python"), snapshot=self.snapshot,
            generated_entries=generated_entries, baseline=baseline,
            allowed_paths=self._allowed_paths(phase, workspace, paths) if generated_entries else (),
            read_base=lambda path: self.git.base_file(state.base_sha or "", path),
            watch_output=self._heartbeat.watch_output if self._heartbeat is not None else None)
        doc_feedback: str | None = None  # review findings for the documenter, set by a docs-only REMEDIATE
        while True:
            remediation = state.remediation_attempts.get(key, 0)
            round_id = remediation + 1
            gate_path = paths["gate"].with_name(f"GATE_RESULT-{round_id}.json")
            gate = self._gate_operation(state, phase, gate_runner, gate_path, f"gate-{round_id}")
            self._stop_on_gate_environment_failure(state, gate)
            self._stop_on_generated_failure(state, gate)
            if not gate["passed"]:
                previous = state.operations.get(f"phase-{phase.number}:gate-{remediation}:{state.phase_attempts[key]}")
                if previous and previous.status == "completed":
                    prior_gate = json.loads(Path(previous.output_path).read_text())
                    if same_failures(prior_gate, gate):
                        allowed = self._allowed_paths(phase, workspace, paths)
                        self._ceiling_reached(state, phase, levers.REMEDIATION_NO_PROGRESS,
                                              failure_detail(gate, workspace, allowed))
                if remediation >= phase.max_remediation_attempts:
                    self._ceiling_reached(state, phase, "REMEDIATION_ATTEMPTS_EXHAUSTED", "the limit on fix rounds for failing tests")
                state.remediation_attempts[key] = remediation + 1
                review_text = json.dumps({"mechanical_gate_failures": gate["details"]}, indent=2)
                remediation_path = paths["result"].with_name(f"PHASE_RESULT-remediation-{remediation + 1}.json")
                phase_result = self._implementer_result(state, self._agent_operation(
                    state, phase, f"remediate-{remediation + 1}", PaidOperation.REMEDIATION, remediation_path,
                    lambda timeout, rp=remediation_path, rt=review_text: codex.implement(phase, rp, timeout, review=rt)))
                continue
            doc_view = None
            if documentation.enabled(self.config):
                doc_view = self._document(state, phase, workspace, baseline, paths, gate_runner, documenter,
                                          phase_result, gate, round_id, doc_feedback)
                doc_feedback = None
                if not doc_view.get("skipped"):
                    gate = doc_view["gates"]["acceptance"]
            delta = self.git.attributed_delta(workspace, baseline, self._allowed_paths(phase, workspace, paths),
                                              base_sha=state.base_sha)
            evidence = self.git.review_evidence(workspace, delta, gate, base_sha=state.base_sha)
            change_paths = [item["path"] for item in delta.changes]
            routing = route_review(change_paths, getattr(phase, "specialists", ()),
                                   self.config.get("specialists", {}))
            gaps = coverage_gaps(delta.changes, evidence["coverage"], routing)
            evidence["review_routing"] = routing
            for item in evidence["coverage"]:
                item["planned_reviewers"] = routing.get(item["path"], [])
            evidence["review_outline"] = review_outline(self.git, workspace, evidence["changed_files"],
                                                        state.base_sha or "")
            attempt = state.phase_attempts[key]
            next_review = state.semantic_review_attempts.get(key, 0) + 1
            routing_file = routing_path(paths["review"].parent, attempt, next_review)
            write_routing(routing_file, {
                "attempt": attempt, "review": next_review, "delta_id": delta.digest,
                "routing": routing, "coverage": evidence["coverage"], "outline": evidence["review_outline"],
                "coverage_gaps": gaps,
            })
            if gaps:
                self._escalate(state, "REVIEW_COVERAGE_GAP", ", ".join(gaps))
            if doc_view is not None:
                evidence["documentation"] = doc_view
            # Park the findings the reviewer could not adjudicate even if it tried — the
            # validator refuses a citation outside this delta's coverage — and un-park the
            # ones this delta has made citable again. Runs on every lap, and only here,
            # because the reviewable set changes with each remediation: a defect fixed by
            # reverting a file drops that path out of the delta, and a later lap that
            # touches a new file brings its parked findings back into scope.
            parked, restored = realign_findings_to_delta(
                state.findings, [item["path"] for item in evidence["coverage"]])
            if parked:
                self.store.event(state, "findings_deferred", phase=phase.number,
                                 count=len(parked), paths=list(parked))
            if restored:
                self.store.event(state, "findings_restored", phase=phase.number,
                                 count=len(restored), paths=list(restored))
            evidence.update({"governance_sha": state.governance_sha, "snapshot_digest": state.snapshot_digest,
                             "base_sha": state.base_sha, "phase": phase.number,
                             "reviewer": {"vendor": self.config["roles"]["reviewer"]["vendor"],
                                          "model": self.config["roles"]["reviewer"]["model_family"],
                                          "prompt_lineage": self.config["roles"]["reviewer"]["prompt_lineage"],
                                          "execution_boundary": self.backend.name},
                             # The reviewer cannot retire a finding it has never been shown,
                             # and cannot guess a prior claim_key. Hand it the register.
                             "open_findings": open_finding_obligations(state.findings),
                             "operator_rulings": operator_rulings(state.findings)})
            if self.evidence is not None:
                evidence["evidence_discrepancies"] = self._discrepancies(state, phase, delta, paths)
            if evidence["unreviewable"] and phase.claude_review_required:
                self._escalate(state, "UNREVIEWABLE_DELTA", ", ".join(evidence["unreviewable"]))
            semantic = state.semantic_review_attempts.get(key, 0) + 1
            if semantic > self.config["limits"]["max_semantic_review_attempts"]:
                self._ceiling_reached(state, phase, "SEMANTIC_REVIEW_ATTEMPTS_EXHAUSTED", "the limit on reviews")
            review_path = paths["review"].with_name(f"REVIEW_RESULT-{semantic}.json")
            calls = []
            if getattr(phase, "specialists", ()):
                calls = self._review_assignments(state, phase, role_runner, evidence, review_path, routing_file)
            else:
                state.semantic_review_attempts[key] = semantic
                review = self._agent_operation(state, phase, f"review-{semantic}", PaidOperation.REVIEW, review_path,
                                               lambda timeout: claude.review(phase, evidence, phase_result, review_path, timeout),
                                               format_retry=True)
            expected = {"governance_sha": state.governance_sha, "snapshot_digest": state.snapshot_digest,
                        "base_sha": state.base_sha, "phase": phase.number, "delta_id": delta.digest,
                        "evidence_digest": evidence["digest"],
                        "reviewer": {"vendor": self.config["roles"]["reviewer"]["vendor"],
                                     "model": self.config["roles"]["reviewer"]["model_family"],
                                     "prompt_lineage": self.config["roles"]["reviewer"]["prompt_lineage"],
                                     "execution_boundary": self.backend.name},
                        "coverage": {(item["path"], item["digest"], item["change_type"])
                                     for item in evidence["coverage"]},
                        "rebuilt_coverage": {(item["path"], item["digest"], item["change_type"])
                                             for item in evidence["coverage"]
                                             if item.get("disposition") == REBUILT_COVERAGE_DISPOSITION}}
            try:
                if calls:
                    candidate = state.findings.copy()
                    partials = accept_reports(calls, expected, candidate, state.snapshot_digest or "")
                    kind = f"review-{semantic}-combine"
                    output = review_path.with_name(f"REVIEW_COMBINE-{attempt}-{semantic}.json")
                    combining_evidence = {**evidence, "open_findings": [
                        item for item in evidence["open_findings"] if item.get("review_source") == "combining"
                    ]}

                    def combine(payload: dict[str, Any]) -> dict[str, Any]:
                        return self._agent_operation(
                            state, phase, kind, PaidOperation.REVIEW_COMBINE, output,
                            lambda timeout: claude.review(phase, {**combining_evidence, **payload},
                                                          phase_result, output, timeout),
                            format_retry=True)

                    review = combine_reviews(partials, evidence["review_outline"], combine, expected,
                                             candidate, state.snapshot_digest or "")
                    write_routing(routing_file, {**read_routing(routing_file),
                                                "assignments": assignment_receipts(calls, semantic)})
                    state.semantic_review_attempts[key] = semantic
                    state.findings.update(candidate)
                    review_path.write_text(json.dumps(review, indent=2, sort_keys=True) + "\n")
                else:
                    validate_review(review, expected)
                    accumulate_findings(state.findings, review, state.snapshot_digest or "")
            except ReviewValidationError as exc:
                state.semantic_review_attempts[key] = semantic
                formats = state.review_format_attempts.get(key, 0) + 1
                state.review_format_attempts[key] = formats
                # Record why the report was rejected; an attempt counter alone hid a
                # trivial vocabulary mismatch behind REVIEW_FORMAT_ATTEMPTS_EXHAUSTED.
                self.store.event(state, "review_format_rejected", attempt=formats,
                                 reason=redact(str(exc), limit=DIAGNOSTIC_LIMIT))
                if formats >= self.config["limits"]["max_review_format_attempts"]:
                    self._ceiling_reached(state, phase, "REVIEW_FORMAT_ATTEMPTS_EXHAUSTED", str(exc))
                continue
            project_history.capture_findings(state.phase_history, review, after_fix_round=False)
            findings = list(state.findings.values())
            budget_available, approvals_valid = self._advance_preconditions(state, phase)
            # A debate cut short (a turn reconciled after a crash) is resumed, not counted as spent.
            unfinished = self._unfinished_debate(state, phase, paths)
            reduction = dict(report=review, findings=findings, mechanical_passed=True, coverage_valid=True,
                             policy={"max_remediation_attempts": phase.max_remediation_attempts,
                                     "debate_enabled": phase.debate_on_architecture_disagreement,
                                     "max_debate_attempts": self.config["limits"]["max_debate_rounds"]},
                             attempts={"remediation": remediation,
                                       "debate": state.debate_attempts.get(key, 0) - bool(unfinished)},
                             budget_available=budget_available, approvals_valid=approvals_valid)
            transition = reduce_review(**reduction)
            self.store.event(state, "review_reduced", rule=transition.rule_id, disposition=transition.disposition,
                             evidence_digest=evidence["digest"], delta_id=delta.digest,
                             reviewer=review["reviewer"])
            if transition.disposition == "ADVANCE":
                break
            if transition.disposition == "REMEDIATE" and doc_view and not doc_view.get("skipped") \
                    and self._documentation_findings_only(findings):
                # Every blocking finding is on a documentation path: the code stands, so the
                # documenter fixes its own work and the implementer is not re-run.
                passes = state.documentation_attempts.get(key, 0)
                if passes >= documentation.max_attempts(self.config):
                    self._ceiling_reached(state, phase, "DOCUMENTATION_ATTEMPTS_EXHAUSTED", transition.rationale)
                doc_feedback = json.dumps(review)
                self._save_doc_feedback(paths, state.phase_attempts[key], f"{round_id}-{passes + 1}", doc_feedback)
                state.documentation_attempts[key] = passes + 1
                self.store.event(state, "documentation_remediation", phase=phase.number, source="review",
                                 attempt=passes + 1)
                continue
            if transition.disposition == "REMEDIATE":
                if remediation >= phase.max_remediation_attempts:
                    self._ceiling_reached(state, phase, "REMEDIATION_ATTEMPTS_EXHAUSTED", transition.rationale)
                docs_findings = self._documentation_findings(findings) if doc_view and not doc_view.get("skipped") else []
                if docs_findings:
                    # The documenter reruns on the remediated code anyway; give it its own findings.
                    doc_feedback = json.dumps({"documentation_findings": docs_findings}, indent=2)
                    self._save_doc_feedback(paths, state.phase_attempts[key], f"{remediation + 2}-{state.documentation_attempts.get(key, 0)}",
                                            doc_feedback)
                state.remediation_attempts[key] = remediation + 1
                remediation_path = paths["result"].with_name(f"PHASE_RESULT-remediation-{remediation + 1}.json")
                phase_result = self._implementer_result(state, self._agent_operation(
                    state, phase, f"remediate-{remediation + 1}", PaidOperation.REMEDIATION, remediation_path,
                    lambda timeout, rp=remediation_path, rt=json.dumps(review): codex.implement(phase, rp, timeout, review=rt)))
                continue
            if transition.disposition == "DEBATE":
                debate_attempt = unfinished or state.debate_attempts.get(key, 0) + 1
                state.debate_attempts[key] = debate_attempt
                debate_path = paths["debate"].with_name(f"DEBATE_RESULT-{debate_attempt}.json")
                # Only the findings that routed the phase here. Handing over the whole
                # register buries the question among resolved and superseded entries, and
                # would make the resulting ADR claim to decide findings it never considered.
                strategic = strategic_findings(findings)
                project_history.capture_debate(state.phase_history, debate_attempt)
                if debate_mode(self.config):
                    result = self._run_debate(state, phase, role_runner, strategic, evidence, debate_attempt, debate_path)
                else:
                    result = self._agent_operation(state, phase, f"debate-{debate_attempt}", PaidOperation.DEBATE, debate_path,
                                                   lambda timeout, dp=debate_path: debate.run(phase, strategic, evidence, dp, timeout))
                validate_debate_result(result)
                project_history.capture_debate(state.phase_history, debate_attempt, result=result.get("decision"))
                project_history.capture_dismissals(state.phase_history, result, strategic)
                if result["status"] != "agreement":
                    self._escalate(state, "DEBATE_UNRESOLVED", result["status"])
                write_adr(paths["adr_proposal"], {"title": f"Phase {phase.number} decision", "debate_id": f"phase-{phase.number}",
                                          "governance_sha": state.governance_sha, "base_sha": state.base_sha,
                                          "evidence_digest": evidence["digest"], "finding_ids": [x["id"] for x in strategic]}, result)
                adr_target = workspace / "decisions" / f"ADR-phase-{phase.number}.md"
                adr_target.parent.mkdir(parents=True, exist_ok=True)
                adr_target.write_bytes(paths["adr_proposal"].read_bytes())
                if remediation >= phase.max_remediation_attempts:
                    self._ceiling_reached(state, phase, "REMEDIATION_ATTEMPTS_EXHAUSTED", "the limit on fix rounds for a recorded decision")
                state.remediation_attempts[key] = remediation + 1
                remediation_path = paths["result"].with_name(f"PHASE_RESULT-adr-{debate_attempt}.json")
                phase_result = self._implementer_result(state, self._agent_operation(
                    state, phase, f"adr-implement-{debate_attempt}", PaidOperation.REMEDIATION, remediation_path,
                    lambda timeout, rp=remediation_path: codex.implement(phase, rp, timeout, adr=paths["adr_proposal"].read_text())))
                continue
            if transition.rule_id == "R7_FAIL_CLOSED":
                unmet = [name for name, held in (("budget", budget_available), ("approvals", approvals_valid))
                         if not held]
                self._escalate(state, "ADVANCE_PRECONDITIONS_UNMET", ", ".join(unmet))
            self._escalate(state, "REVIEW_BLOCKED", transition.rationale)
        self._heartbeat_step(phase.number, "commit")
        publication_delta = self.git.attributed_delta(
            workspace, baseline, self._allowed_paths(phase, workspace, paths), base_sha=state.base_sha)
        if publication_delta.digest != delta.digest:
            self._escalate(state, "DELTA_CHANGED_AFTER_REVIEW", "what would be committed doesn't match what the reviewer saw")
        delta = publication_delta
        self._require_complete_records(state, phase)
        branch = self.git.apply_and_commit(workspace, delta, phase, state.base_sha or "")
        state.active_branch, state.phase_step = branch, "committed"
        self.store.event(state, "phase_committed", phase=phase.number, branch=branch)
        self._seal_evidence(state, phase)
        if phase.merge_policy == "human":
            self._require_approval(state, phase, f"merge-phase-{phase.number}")
        self._finish_phase(state, phase, branch)

    def _bind_attempt(self, state: BuildState) -> None:
        state.base_sha = self.git.current_sha()
        anchor = getattr(self, "anchor", None)
        if anchor:
            state.governance_sha = anchor["governance_sha"]
            state.snapshot_digest = anchor["snapshot_digest"]
        state.deadline_at = self._phase_deadline()

    def _implementer_result(self, state: BuildState, result: dict[str, Any]) -> dict[str, Any]:
        """Act on the status the implementer reported, before anything reviews or merges it.

        The pinned contract admits `complete`, `blocked` and `failed`, and buildctl used to
        validate the field and then ignore it: a `blocked` result went on to review, merge and
        `phase_completed`, so a phase that said it could not be done was recorded as done, and
        every later phase inherited the contradiction. Only `complete` continues now.

        `blocked` is a decision point, not a machinery failure, so it waits for a human without
        counting toward the consecutive-failure ceiling: resolve the prerequisite, then `retry`.
        `failed` is the implementer saying the attempt went wrong, and counts like any failure.
        """
        state.phase_history["summary"] = result.get("summary")
        status = result.get("status")
        if status == "complete":
            return result
        risks = [str(item) for item in result.get("risks") or []]
        questions = [str(item) for item in result.get("architecture_questions") or []]
        # escalation_detail is bounded at 500 characters: the unblock action comes first so
        # truncation never drops it; the full result stays in the phase artifacts.
        unblock = "; ".join(risks[-1:] + questions[:1] + risks[:-1] + questions[1:])
        detail = " | ".join(part for part in (unblock, str(result.get("summary") or "")) if part)
        code = "PHASE_BLOCKED" if status == "blocked" else "PHASE_FAILED"
        self.store.event(state, "phase_result_refused", phase=state.current_phase, status=status, code=code)
        self._escalate(state, code, detail or f"implementer reported {status}")
        raise AssertionError("unreachable")

    def _attempt_records(self, state: BuildState, phase: Phase) -> list[dict[str, Any]]:
        attempt = state.phase_attempts[str(phase.number)]
        return [record for record in phase_records(self.control_root, phase.number)
                if record["header"].get("attempt") == attempt]

    def _discrepancies(self, state: BuildState, phase: Phase, delta: Any, paths: dict[str, Path]) -> list[dict[str, Any]]:
        flags = discrepancies(self._attempt_records(state, phase), [*delta.added_or_modified, *delta.deleted],
                              exempt=(f"decisions/ADR-phase-{phase.number}.md",))  # The kernel wrote that one.
        target = paths["result"].with_name("EVIDENCE_FLAGS.json")
        target.write_text(json.dumps({"flags": flags, "generated_at": now()}, indent=2, sort_keys=True) + "\n")
        return flags

    def _require_complete_records(self, state: BuildState, phase: Phase) -> None:
        """Checked before the commit, because a retry from here still gets a fresh workspace."""
        if self.evidence is None:
            return
        unclosed = unclosed_records(self.control_root, phase.number, state.phase_attempts[str(phase.number)])
        if unclosed:
            self._escalate(state, "AGENT_RECORD_INCOMPLETE", ", ".join(unclosed))

    def _seal_evidence(self, state: BuildState, phase: Phase) -> None:
        """Write this phase's receipt. Before approval and publication, so both can rely on it."""
        if self.evidence is None:
            return
        branch_name = state.active_branch or f"build/phase-{phase.number}"
        receipts = EvidenceBranch(self.root, self.runner)
        code_commit = self.git._git("rev-parse", f"refs/heads/{branch_name}").stdout.strip()
        tree_hash = self.git._git("rev-parse", f"{code_commit}^{{tree}}").stdout.strip()
        attempt = state.phase_attempts[str(phase.number)]
        changed = self.git._git("diff", "--name-only", state.base_sha or "", code_commit).stdout.split("\n")
        flags = discrepancies(self._attempt_records(state, phase), [path for path in changed if path],
                              exempt=(f"decisions/ADR-phase-{phase.number}.md",))
        try:
            if receipts.find(code_commit):
                return
            manifest = build_manifest(self.control_root, self.config, phase=phase.number, code_commit=code_commit,
                                      tree_hash=tree_hash, base_sha=state.base_sha or "",
                                      governance_sha=state.governance_sha or "", attempt=attempt,
                                      previous=receipts.latest_manifest_sha(), flags=flags,
                                      ledger=self.budget._entries())
            sha = receipts.append(manifest, self.control_root / "tmp")
        except (RecordIncomplete, EvidenceError, OSError) as exc:
            self._escalate(state, "AGENT_RECORD_INCOMPLETE", f"the receipt could not be sealed: {exc}")
        self.store.event(state, "evidence_sealed", phase=phase.number, code_commit=code_commit, manifest_sha256=sha)

    def _phase_history_record(self, state: BuildState, number: int, stop: dict | None = None):
        attempt = state.phase_attempts.get(str(number))
        if self._history_home is None or not attempt:
            return None
        machine = project_history.machine_identity(self._history_home)
        project, secret_values = project_history.project_identity(self.git)
        secret_values.extend(self._history_credentials())
        label = os.environ.get("BUILDCTL_MACHINE_LABEL")
        entry = project_history.make_entry(project, machine, label, number, attempt,
                                           state.phase_history, stop, secret_values,
                                           calls=lesson_calls(self.control_root, number, attempt))
        ref = project_history.HistoryRef(self.root, self.runner, machine)
        return ref, entry, self.control_root / "tmp"

    def _history_credentials(self) -> list[str]:
        return [os.environ[name] for role in self.config.get("roles", {}).values()
                for name in role.get("credential_env", []) if os.environ.get(name)]

    def _record_terminal_history(self, state: BuildState) -> None:
        if state.phase_step == "committed" or levers.unknown_operations(state):
            return
        if state.escalation_code in {
            "CHECKPOINT_REQUIRED", "DEBATE_REQUIRES_HUMAN", "DEBATE_AWAITING_DECISION",
            "OPERATION_TIMEOUT_UNKNOWN", "UNKNOWN_EXTERNAL_OPERATION", "STALE_RUN_UNKNOWN_OPERATION",
        }:
            return
        self._record_stopped_history(state)

    def _record_stopped_history(self, state: BuildState) -> None:
        if state.current_phase is None:
            return
        checkpoint = state.pending_approval.checkpoint if state.pending_approval else None
        self._write_phase_history(state, state.current_phase, explain(state.escalation_code, checkpoint))

    def _write_phase_history(self, state: BuildState, number: int, stop: dict | None = None,
                             *, push_receipts: bool = False) -> None:
        try:
            history = self._phase_history_record(state, number, stop)
            if history:
                ref, entry, scratch = history
                if push_receipts:
                    remote = self.config["git"]["remote"]
                    try:
                        ref.sync(remote)
                    finally:
                        ref.append(entry, scratch)
                    ref.push(remote)
                else:
                    ref.append(entry, scratch)
        except Exception as exc:
            self.store.event(state, "history_write_failed", phase=number,
                             detail=project_history.history_error_detail(exc, self._history_credentials()))

    def _finish_phase(self, state: BuildState, phase: Phase, branch: str) -> None:
        self._heartbeat_step(phase.number, "publish")
        if self._history_home is not None and state.phase_attempts.get(str(phase.number)):
            push_receipts = self.git.pushes_receipts()
            publication = self.git.publish(phase, atomic_receipts=push_receipts)
            self._write_phase_history(state, phase.number, push_receipts=push_receipts)
        else:
            publication = self.git.publish(phase)
        if phase.number not in state.completed_phases:
            state.completed_phases.append(phase.number)
            state.last_failure = None
        workspace = Path(state.workspace) if state.workspace else None
        state.current_phase, state.workspace, state.active_branch, state.phase_step = None, None, None, "pending"
        state.consecutive_failures = 0
        self.store.event(state, "phase_completed", phase=phase.number, branch=branch, publication=publication)
        if phase.number == self.config["checkpoints"]["mvp_completion"]:
            self._require_approval(state, phase, "mvp_completion")
            return
        try:
            lesson_drafting.draft_pending(self, state, workspace)
        except Exception as exc:
            self.store.event(state, "lesson_drafting_failed", phase=phase.number,
                             code="LESSON_DRAFT_CALL_FAILED", error_type=type(exc).__name__)
            print("Could not draft lessons. See the build audit log.", file=sys.stderr)

    def draft_lessons(self) -> int:
        with self.store.lock_when_stopped() as state:
            if self.dry_run or draft_settings(self.config) is None:
                return 0
            require_fresh_conformance(self.control_root, self.backend, self.anchor["snapshot_digest"])
            workspace = Path(state.workspace) if state.workspace else None
            return lesson_drafting.draft_pending(self, state, workspace, retry=True)

    def _implementer_briefs(self, state: BuildState, phase: Phase, runner: RoleRunner,
                            directory: Path) -> tuple[dict[str, Any], ...]:
        roster = self.config.get("specialists", {})
        names = brief_names(phase, roster)
        if not names:
            return ()
        attempt = state.phase_attempts[str(phase.number)]
        paid = PaidOperation.IMPLEMENT_BRIEF
        context = replace(runner.context, read_only_workspace=True)
        briefs = {}
        pending = []
        for index, name in enumerate(names, 1):
            kind = f"{OPERATION_PREFIX}{index}"
            operation_id = f"phase-{phase.number}:{kind}:{attempt}"
            output = directory / f"IMPLEMENT_BRIEF-{attempt}-{index}.json"
            operation = state.operations.get(operation_id)
            if operation and operation.status == "completed":
                briefs[name] = json.loads(Path(operation.output_path or output).read_text())
                continue
            if operation and operation.status in {"started", "unknown"}:
                self._escalate(state, "UNKNOWN_EXTERNAL_OPERATION", operation_id)
            if operation and operation.status == "failed" and operation.detail_code != "HUMAN_AUTHORIZED_RETRY":
                self._escalate(state, "AGENT_OPERATION_FAILED", operation_id)
            pending.append((name, kind, operation_id, output, operation is not None))
        if pending:
            try:
                self._require_authentication("implementer")
                cost = configured_cost(self.config, paid)
                self._reserve_paid(state, [(paid.value, phase.number, operation_id, cost)
                                           for _, _, operation_id, _, _ in pending])
            except (AuthenticationRequired, HostAuthUnsupported) as exc:
                self._escalate(state, "AUTHENTICATION_REQUIRED", str(exc))
            except LimitExceeded as exc:
                self._escalate(state, "DAILY_BUDGET_UNAVAILABLE", str(exc))
        for name, kind, operation_id, output, retry in pending:
            self._reserve_paid(state, [(paid.value, phase.number, operation_id, cost)])
            self._heartbeat_step(phase.number, kind)
            timeout = self._remaining_seconds(state)
            if retry:
                runtime = operation_output_path(context.workspace, output).parent
                if runtime.is_dir():
                    shutil.rmtree(runtime)
            record = None
            if self.evidence is not None:
                record = EvidenceStore(self.control_root, operation=(operation_id, phase.number, attempt),
                                       assignment=f"specialist:{name}")
            brief_runner = RoleRunner(self.config, self.backend, context, self.runner, record,
                                      usage=getattr(self, "usage", None))
            brief_runner.lesson_attempt = attempt
            operation = self._start_agent_operation(state, phase, operation_id, kind, paid, output,
                                                    "implementer", context.workspace)
            briefs[name] = self._finish_agent_operation(
                state, phase, operation, output,
                lambda: run_brief(brief_runner, self.snapshot, phase, name, roster[name], output, timeout),
                format_retry=False, records=record, stop=self._escalate)
        return tuple(briefs[name] for name in names)

    def _review_assignments(self, state: BuildState, phase: Phase, runner: RoleRunner,
                            evidence: dict[str, Any], output: Path, routing_file: Path) -> list[ReviewAssignment]:
        attempt = state.phase_attempts[str(phase.number)]
        source = runner.context.workspace.resolve()
        directory = Path(tempfile.mkdtemp(prefix="review-", dir=source.parent))
        retained = set()
        try:
            calls = assignments(phase.specialists, self.config["specialists"], evidence,
                                self.snapshot, directory, output, attempt)
            pending = []
            reservations = []
            try:
                paid = PaidOperation.REVIEW_COMBINE
                semantic = int(output.stem.removeprefix("REVIEW_RESULT-"))
                previous = read_routing(routing_path(output.parent, attempt, semantic - 1)).get("assignments", {})
                combine_id = f"phase-{phase.number}:review-{semantic}-combine:{attempt}"
                reservations.append((paid.value, phase.number, combine_id, configured_cost(self.config, paid)))
                for call in calls:
                    operation_id = f"phase-{phase.number}:{call.kind}:{attempt}"
                    operation = state.operations.get(operation_id)
                    if operation and operation.status == "completed":
                        call.report = json.loads(Path(operation.output_path or call.output).read_text())
                        continue
                    if operation and operation.status in {"started", "unknown"}:
                        self._escalate(state, "UNKNOWN_EXTERNAL_OPERATION", operation_id)
                    if operation and operation.status == "failed":
                        code = operation.detail_code or ""
                        if code.endswith(FORMAT_RETRYABLE_SUFFIXES):
                            call.report = {}
                            continue
                        if code != "HUMAN_AUTHORIZED_RETRY":
                            self._escalate(state, "AGENT_OPERATION_FAILED", operation_id)
                    if operation is None and carry_review(call, previous, state.operations, attempt):
                        continue
                    paid = call.paid_operation
                    reservations.append((paid.value, phase.number, operation_id, configured_cost(self.config, paid)))
                    pending.append((call, operation_id))
                rates = [configured_cost(self.config, PaidOperation.REVIEW_COMBINE)]
                rates.extend(configured_cost(self.config, call.paid_operation)
                             for call in calls if call.carried_from is None)
                estimate = sum(Decimal(str(rate)) for rate in rates)
                write_routing(routing_file, {**read_routing(routing_file), "review_estimate_usd": float(estimate)})
                combining = state.operations.get(combine_id)
                if pending or combining is None or combining.status != "completed":
                    self._require_authentication("reviewer")
                if not pending:
                    self._reserve_paid(state, reservations)
                    return calls
                for call, _ in pending:
                    call.stage(source)
                    self.git.prepare_agent_workspace(call.workspace)
                timeout = self._remaining_seconds(state)
                self._reserve_paid(state, reservations)
            except (AuthenticationRequired, HostAuthUnsupported) as exc:
                self._escalate(state, "AUTHENTICATION_REQUIRED", str(exc))
            except LimitExceeded as exc:
                self._escalate(state, "DAILY_BUDGET_UNAVAILABLE", str(exc))
            self._heartbeat_step(phase.number, "review-assignments")
            started = []
            for call, operation_id in pending:
                context = replace(runner.context, role="reviewer", workspace=call.workspace, source_workspace=source,
                                  peer_workspaces=tuple(peer.workspace for peer, _ in pending if peer is not call))
                record = None
                if self.evidence is not None:
                    record = EvidenceStore(self.control_root, operation=(operation_id, phase.number, attempt),
                                           assignment=call.evidence["review_assignment"])
                review_runner = RoleRunner(self.config, self.backend, context, self.runner, record,
                                           usage=getattr(self, "usage", None))
                review_runner.lesson_attempt = attempt
                adapter = ClaudeAdapter(review_runner, self.snapshot)
                operation = self._start_agent_operation(state, phase, operation_id, call.kind, call.paid_operation,
                                                        call.output, "reviewer", call.workspace)
                started.append((call, adapter, operation, record))
            stops = []
            with ThreadPoolExecutor(max_workers=len(started)) as executor:
                futures = [executor.submit(adapter.review, phase, call.evidence, {}, call.output, timeout,
                                           extra_skills=call.skills) for call, adapter, _, _ in started]
                for (call, _, operation, record), future in zip(started, futures):
                    try:
                        call.report = self._finish_agent_operation(
                            state, phase, operation, call.output, future.result, format_retry=True,
                            records=record, stop=_defer_review_stop)
                    except ReviewCallStopped as exc:
                        stops.append(exc.args)
                    except Exception as exc:
                        operation.status, operation.detail_code = "failed", "AGENT_OPERATION_FAILED"
                        detail = redact(str(exc), limit=DIAGNOSTIC_LIMIT)
                        self.store.event(state, "operation_failed", operation=operation.id,
                                         code=operation.detail_code, diagnostic=detail)
                        stops.append((operation.detail_code, detail))
                    if operation.status == "unknown":
                        retained.add(call.workspace)
            if stops:
                code, detail = next((stop for stop in stops if stop[0] == "OPERATION_TIMEOUT_UNKNOWN"), stops[0])
                self._escalate(state, code, detail)
            return calls
        finally:
            if retained:
                for path in directory.iterdir():
                    if path not in retained:
                        shutil.rmtree(path)
            else:
                shutil.rmtree(directory)

    def _agent_operation(self, state: BuildState, phase: Phase, kind: str, paid_operation: PaidOperation,
                         output: Path, function: Any,
                         format_retry: bool = False, role: str | None = None) -> dict[str, Any]:
        operation_id = f"phase-{phase.number}:{kind}:{state.phase_attempts[str(phase.number)]}"
        operation = state.operations.get(operation_id)
        if operation and operation.status == "completed":
            return json.loads(Path(operation.output_path or output).read_text())
        if operation and operation.status in {"started", "unknown"}:
            self._escalate(state, "UNKNOWN_EXTERNAL_OPERATION", operation_id)
        self._heartbeat_step(phase.number, kind)
        # A debate turn names its speaker: either side may take a turn.
        role_name = role or {PaidOperation.IMPLEMENTATION: "implementer", PaidOperation.REMEDIATION: "implementer",
                             PaidOperation.REVIEW: "reviewer", PaidOperation.REVIEW_COMBINE: "reviewer",
                             PaidOperation.DEBATE: "arbiter",
                             PaidOperation.DOCUMENTATION: "documenter",
                             PaidOperation.DOCUMENTATION_REMEDIATION: "documenter"}[paid_operation]
        try:
            self._require_authentication(role_name)
        except (AuthenticationRequired, HostAuthUnsupported) as exc:
            self._escalate(state, "AUTHENTICATION_REQUIRED", str(exc))
        # Reserve before the operation is recorded as started. A refused reservation means
        # nothing was launched, so it must not leave a `started` operation behind that no
        # later run can account for.
        try:
            self._reserve_paid(state, [(paid_operation.value, phase.number, operation_id,
                                        configured_cost(self.config, paid_operation))])
        except LimitExceeded as exc:
            self._escalate(state, "DAILY_BUDGET_UNAVAILABLE", str(exc))
        operation = self._start_agent_operation(state, phase, operation_id, kind, paid_operation, output,
                                                role_name, Path(state.workspace or self.root))
        if self.evidence is not None:
            self.evidence.operation = (operation_id, phase.number, state.phase_attempts[str(phase.number)])
        return self._finish_agent_operation(state, phase, operation, output,
                                            lambda: function(self._remaining_seconds(state)),
                                            format_retry=format_retry, records=self.evidence, stop=self._escalate)

    def _phase_cost_limit(self, state: BuildState, phase: int) -> Decimal | None:
        limit = self.config["limits"].get("max_phase_cost_usd")
        if limit is None:
            return None
        grants = state.phase_cost_grants.get(str(phase), [])
        return Decimal(str(limit)) + sum(Decimal(str(amount)) for amount in grants)

    def _reserve_paid(self, state: BuildState, reservations: list[tuple[str, int, str, float]]) -> None:
        try:
            self.budget.reserve_batch(reservations, phase_limit=self._phase_cost_limit(state, reservations[0][1]))
        except PhaseCostExceeded as exc:
            self._escalate(state, PHASE_COST_LIMIT, str(exc))
        except LimitExceeded as exc:
            self._escalate(state, "DAILY_BUDGET_UNAVAILABLE", str(exc))

    def _start_agent_operation(self, state: BuildState, phase: Phase, operation_id: str, kind: str,
                               paid_operation: PaidOperation, output: Path, role_name: str,
                               workspace: Path) -> Operation:
        operation = Operation(operation_id, kind, phase.number, status="started", output_path=str(output),
                              untrusted_output_path=str(operation_output_path(workspace, output)), started_at=now())
        state.operations[operation_id] = operation
        if paid_operation in {PaidOperation.REMEDIATION, PaidOperation.DOCUMENTATION_REMEDIATION}:
            project_history.mark_fix_round(state.phase_history)
        self.store.event(state, "operation_started", operation=operation_id,
                         paid_operation=paid_operation.value, role=role_name,
                         network_allowed=self.config["roles"][role_name]["network"])
        if hasattr(self, "usage"):
            self.usage.operations[output] = (phase.number, operation_id)
        return operation

    def _finish_agent_operation(self, state: BuildState, phase: Phase, operation: Operation, output: Path,
                                function: Any, *, format_retry: bool, records: EvidenceStore | None,
                                stop: Any) -> dict[str, Any]:
        operation_id = operation.id
        try:
            try:
                result = function()
            finally:
                if hasattr(self, "usage"):
                    self.usage.operations.pop(output, None)
                self._heartbeat_step(phase.number, "process-result")
                if records is not None:
                    while records.closed:
                        self.store.event(state, "agent_record_closed", **records.closed.pop(0))
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
            operation.output_digest = digest_file(output)
            operation.status, operation.completed_at = "completed", now()
            self.store.event(state, "operation_completed", operation=operation_id, digest=operation.output_digest)
            return result
        except subprocess.TimeoutExpired:
            operation.status = "unknown"
            stop(state, "OPERATION_TIMEOUT_UNKNOWN", operation_id)
        except RecordIncomplete as exc:
            operation.status, operation.detail_code = "failed", "AGENT_RECORD_INCOMPLETE"
            self.store.event(state, "operation_failed", operation=operation_id, code=operation.detail_code,
                             diagnostic=redact(str(exc), limit=DIAGNOSTIC_LIMIT))
            stop(state, "AGENT_RECORD_INCOMPLETE", str(exc))
        except DebateRequiresHuman as exc:
            # Not a failure: the request is written and waits for a human. The operation is
            # still closed as failed, so retry is not blocked as unknown, and the next run finds
            # it by output path when it consumes the result.
            operation.status, operation.detail_code = "failed", str(exc)
            self.store.event(state, "operation_failed", operation=operation_id, code=operation.detail_code,
                             diagnostic=str(exc))
            # Bind the wait like an approval, so the console can offer Decide for it: the same
            # record, nonce and staleness checks as a debate the agents could not settle.
            self._await_interactive_decision(state, phase, Path(exc.request))
            self._escalate(state, "DEBATE_REQUIRES_HUMAN", str(exc.request))
        except AgentError as exc:
            # RoleRunner has already redacted staged/configured secrets out of this message;
            # keep the stable code for control flow and a bounded detail for the operator.
            message = str(exc)
            operation.status, operation.detail_code = "failed", message.split(":", 1)[0]
            diagnostic = redact(message, limit=DIAGNOSTIC_LIMIT)
            self.store.event(state, "operation_failed", operation=operation_id,
                             code=operation.detail_code, diagnostic=diagnostic)
            if format_retry and operation.detail_code.endswith(FORMAT_RETRYABLE_SUFFIXES):
                return {}
            stop(state, "AGENT_OPERATION_FAILED", diagnostic)
        raise AssertionError("unreachable")

    def _advance_preconditions(self, state: BuildState, phase: Phase) -> tuple[bool, bool]:
        """The two ADVANCE predicates the reducer cannot see: (budget_available, approvals_valid).

        Both used to be passed as literal True, which left the reducer's R7_FAIL_CLOSED branch
        unreachable from its only caller. Each is evaluated fail-closed: an unreadable ledger
        or an unverifiable approval counts as not held.

        Budget: the ledger must be intact and today's spend within the daily limit. Advancing
        spends nothing, so reaching the limit exactly does not block it.
        Approvals: nothing may be pending, and a phase behind a checkpoint must still carry an
        approval scoped to this attempt, this governance SHA and the current tree.
        """
        try:
            budget_available = self.budget.spent_today() <= self.budget.daily_limit
        except LimitExceeded:
            budget_available = False
        approvals_valid = state.pending_approval is None
        if approvals_valid and phase.number in self.config["checkpoints"]["before_phases"]:
            try:
                approvals_valid = self._approval_recorded(state, phase, f"phase-{phase.number}")
            except GitSafetyError:
                approvals_valid = False
        return budget_available, approvals_valid

    def _require_authentication(self, role: str) -> None:
        role_config = self.config["roles"][role]
        mode = role_config.get("auth_mode", "environment")
        if mode == "none":
            return
        if mode == "environment":
            missing = [key for key in role_config.get("credential_env", []) if not os.environ.get(key)]
            if missing:
                raise AuthenticationRequired(role, "set the configured credential environment")
            return
        if mode == "host_cli":
            result = AuthPreflight(self.runner, self.config).check()
            cli = skills.harness(role_config.get("command", []))
            if role not in {"implementer", "reviewer", "documenter"}:
                raise HostAuthUnsupported(f"{role} host_cli authentication is unsupported")
            # Codex in any role uses its staged login; a Claude login serves only the reviewer.
            if cli == "codex" or (cli is None and role in {"implementer", "documenter"}):
                if not result.get("codex", result.get("implementer", {})).get("authenticated"):
                    raise AuthenticationRequired("openai", "codex login")
                validate_codex_auth()
                return
            if role == "reviewer":
                return
            raise HostAuthUnsupported(f"a Claude {role} cannot use host_cli; use auth_mode environment "
                                      "with CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`")
        raise HostAuthUnsupported(f"{role} authentication mode is unsupported")

    def _gate_operation(self, state: BuildState, phase: Phase, gate_runner: MechanicalGates, output: Path,
                        kind: str = "gate") -> dict[str, Any]:
        operation_id = f"phase-{phase.number}:{kind}:{state.phase_attempts[str(phase.number)]}"
        existing = state.operations.get(operation_id)
        if existing and existing.status == "completed":
            return json.loads(Path(existing.output_path or output).read_text())
        if existing and existing.status in {"started", "unknown"}:
            self._escalate(state, "UNKNOWN_EXTERNAL_OPERATION", operation_id)
        operation = Operation(operation_id, "gate", phase.number, status="started", output_path=str(output), started_at=now())
        state.operations[operation_id] = operation
        self.store.event(state, "operation_started", operation=operation_id)
        self._heartbeat_step(phase.number, kind)
        result = self._run_gate(state, phase, gate_runner, operation)
        self._heartbeat_step(phase.number, "process-result")
        value = {"passed": result.passed, "details": result.details}
        write_gate_result(output, result, self._metadata(state))
        operation.status, operation.output_digest, operation.completed_at = "completed", digest_file(output), now()
        self.store.event(state, "operation_completed", operation=operation_id)
        return value

    def _run_gate(self, state: BuildState, phase: Phase, gate_runner: MechanicalGates,
                  operation: Operation) -> GateResult:
        try:
            return gate_runner.run(phase, self._remaining_seconds(state))
        except RoleTempError as exc:
            diagnostic = redact(str(exc), limit=DIAGNOSTIC_LIMIT)
            operation.status, operation.detail_code = "failed", "GATE_TEMP_FOLDER_FAILED"
            self.store.event(state, "operation_failed", operation=operation.id,
                             code=operation.detail_code, diagnostic=diagnostic)
            self._escalate(state, "AGENT_OPERATION_FAILED", diagnostic)
        raise AssertionError("unreachable")

    def _stop_on_generated_failure(self, state: BuildState, gate: dict[str, Any]) -> None:
        for item in gate["details"]:
            if item.get("gate") == "generated_file" and not item["passed"]:
                self._escalate(state, GENERATED_FILE_MISMATCH, f'{item["target"]}\n{item["output"]}')

    def _stop_on_gate_environment_failure(self, state: BuildState, gate: dict[str, Any]) -> None:
        """Stop before remediation when the machine could not set up or run a check."""
        for item in gate["details"]:
            if item.get("environment") and not item["passed"]:
                target = item["target"]
                if not isinstance(target, str):
                    target = " ".join(target)
                self._escalate(state, GATE_ENVIRONMENT_FAILURE, f'{target}\n{item["output"]}')

    def _phase_deadline(self) -> str:
        """Wall-clock deadline for a phase attempt that is starting now."""
        return (datetime.now(timezone.utc)
                + timedelta(minutes=self.config["limits"]["max_phase_minutes"])).isoformat()

    def _release_phase_baseline(self, phase_number: int | None) -> None:
        """Drop the manifest baseline belonging to a workspace that is being discarded.

        The baseline describes the clone the previous attempt started from. A fresh attempt
        clones again — potentially from a newer base SHA — so a retained baseline would
        mis-attribute the next delta.
        """
        if phase_number is None:
            return
        (self.control_root / f"phase-{phase_number}-baseline.json").unlink(missing_ok=True)

    def _remaining_seconds(self, state: BuildState) -> float:
        if not state.deadline_at:
            raise RuntimeError("phase deadline is missing")
        remaining = (datetime.fromisoformat(state.deadline_at) - datetime.now(timezone.utc)).total_seconds()
        if remaining <= 0:
            self._escalate(state, "PHASE_DEADLINE_EXCEEDED", "the phase ran past its time limit")
        return remaining

    def _checkpoint(self, state: BuildState, phase: Phase) -> None:
        if phase.number in self.config["checkpoints"]["before_phases"]:
            if not self._approval_recorded(state, phase, f"phase-{phase.number}"):
                self._require_approval(state, phase, f"phase-{phase.number}")

    def _approval_recorded(self, state: BuildState, phase: Phase, checkpoint: str) -> bool:
        return any(item["event"] == "checkpoint_approved"
                   and item.get("scope", {}).get("checkpoint") == checkpoint
                   and item.get("scope", {}).get("phase") == phase.number
                   and item.get("scope", {}).get("phase_attempt") == state.phase_attempts[str(phase.number)]
                   and item.get("scope", {}).get("governance_sha") == state.governance_sha
                   and item.get("scope", {}).get("tree_hash") == self.git.tree_hash()
                   for item in state.history)

    def _require_approval(self, state: BuildState, phase: Phase, checkpoint: str) -> None:
        requirement = ApprovalRequirement(checkpoint, phase.number, state.phase_attempts[str(phase.number)],
                                          self.git.tree_hash(), state.governance_sha or "", state.generation,
                                          secrets.token_hex(16))
        state.pending_approval = requirement
        self._escalate(state, "CHECKPOINT_REQUIRED", checkpoint)

    def _ceiling_reached(self, state: BuildState, phase: Phase, code: str, detail: str) -> None:
        """A bounded budget is exhausted: escalate, unless a human authorized this exact one.

        Every ceiling routes through here so the extra-attempt grant means the same thing
        everywhere. A grant only lets execution continue when it names this phase and this
        ceiling code, has been authorized through `retry --authorize-extra-attempt` with a
        matching nonce, and has not already been spent — and it is consumed on use, so it
        buys exactly one pass. Anything else escalates.
        """
        grant = state.extra_attempt_grant
        if (grant and grant.phase == phase.number and grant.ceiling_code == code
                and grant.authorized and not grant.consumed):
            grant.consumed = True
            self.store.event(state, "extra_attempt_consumed", phase=phase.number, ceiling=code)
            return
        self._escalate(state, code, detail)

    def _escalate(self, state: BuildState, code: str, detail: str) -> None:
        if code not in levers.WAITING_CODES:
            state.consecutive_failures += 1
            if state.consecutive_failures >= self.config["limits"]["max_consecutive_failures"]:
                code = "MAX_CONSECUTIVE_FAILURES_EXHAUSTED"
                detail = "consecutive failure ceiling reached; explicit extra-attempt authorization required"
        state.status, state.escalation_code = "human_escalation", code
        if (levers.offers_extra_attempt(code) or code == PHASE_COST_LIMIT) and state.current_phase is not None:
            state.extra_attempt_grant = ExtraAttemptGrant(state.current_phase, code, state.generation,
                                                          secrets.token_hex(16))
        state.escalation_detail = redact(detail, limit=500)
        self.store.event(state, "human_escalation", code=code)
        self._record_terminal_history(state)
        raise HumanEscalation(code)

    def _metadata(self, state: BuildState) -> dict[str, str]:
        return {"governance_sha": state.governance_sha or "", "snapshot_digest": state.snapshot_digest or "",
                "base_sha": state.base_sha or "", "isolation_backend": state.isolation_backend or ""}

    def _paths(self, phase: Phase) -> dict[str, Path]:
        directory = self.control_root / "artifacts" / f"phase-{phase.number}"
        directory.mkdir(parents=True, exist_ok=True)
        return {"result": directory / "PHASE_RESULT.json", "review": directory / "REVIEW_RESULT.json",
                "debate": directory / "DEBATE_RESULT.json", "gate": directory / "GATE_RESULT.json",
                "adr_proposal": directory / f"ADR-phase-{phase.number}.proposed.md"}

    def _allowed_paths(self, phase: Phase, workspace: Path, paths: dict[str, Path]) -> tuple[str, ...]:
        relative = f"decisions/ADR-phase-{phase.number}.md"
        target = workspace / relative
        # With documentation on, documentation paths belong to the phase too.
        allowed = (*phase.allowed_paths, *(documentation.patterns(self.config)
                                           if documentation.enabled_for(self.config, phase) else ()))
        if paths["adr_proposal"].is_file() and target.is_file():
            if digest_file(paths["adr_proposal"]) != digest_file(target):
                raise GitSafetyError("ADR import differs from validated supervisor proposal")
            return (*allowed, relative)
        return tuple(allowed)

    def _documentation_findings_only(self, findings: list[dict[str, Any]]) -> bool:
        """True when every finding that blocks the phase cites a documentation path.

        The area is derived here, from the cited path, rather than authored by the reviewer: the
        finding schema and the review protocol version stay as every governed repository pins them.
        """
        blocking = self._blocking(findings)
        return bool(blocking) and len(self._documentation_findings(blocking)) == len(blocking)

    @staticmethod
    def _blocking(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [item for item in findings if item.get("status", "open") not in NON_BLOCKING_FINDING_STATUSES
                and SEVERITY.get(item.get("severity"), 0) >= SEVERITY["HIGH"]]

    def _documentation_findings(self, findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Blocking findings about documentation: filed on a documentation path, or of kind `documentation`
        (a stale doc the phase did not touch can only be cited against the code that made it stale)."""
        globs = documentation.patterns(self.config)
        return [item for item in self._blocking(findings)
                if item.get("kind") == "documentation" or documentation.matches(str(item.get("path", "")), globs)]

    def _document(self, state: BuildState, phase: Phase, workspace: Path, baseline: dict[str, str],
                  paths: dict[str, Path], gate_runner: MechanicalGates, documenter: DocumenterAdapter,
                  phase_result: dict[str, Any], gate: dict[str, Any], round_id: int,
                  feedback: str | None) -> dict[str, Any]:
        """Run the documenter on the passing implementation, then its gates, until they pass.

        Operation labels carry the code lap and the documenter pass, so a restart, or a lap the
        reviewer sent back for a format problem, replays the work already done instead of paying
        for it twice. Returns what the reviewer is shown.
        """
        if not documentation.enabled_for(self.config, phase):
            return {"skipped": True}
        key, mode = str(phase.number), documentation.mode(self.config)
        while True:
            passes = state.documentation_attempts.get(key, 0)
            label = f"{round_id}-{passes}"
            operation_id = f"phase-{phase.number}:document-{label}:{state.phase_attempts[key]}"
            before_path = paths["result"].with_name(f"DOC_BEFORE-{label}.json")
            finished = state.operations.get(operation_id)
            if not (finished and finished.status == "completed" and before_path.is_file()):
                purge_ephemeral_artifacts(workspace)
                before_path.write_text(json.dumps(self.git.manifest(workspace), sort_keys=True))
            before = self.git.baseline_modes(json.loads(before_path.read_text()), state.base_sha or "")
            output = paths["result"].with_name(f"DOC_RESULT-{label}.json")
            feedback = feedback or self._doc_feedback(paths, state.phase_attempts[key], label)
            context: dict[str, Any] = {}
            if not (finished and finished.status == "completed"):
                # Before the call is reserved and marked started: a refused delta must not leave
                # a paid operation behind that no later run can account for.
                context = self.git.review_evidence(workspace, self.git.attributed_delta(
                    workspace, baseline, self._allowed_paths(phase, workspace, paths), base_sha=state.base_sha),
                    gate, base_sha=state.base_sha)
                context["phase_result"] = phase_result

            def write(timeout: float, output: Path = output, feedback: str | None = feedback,
                      context: dict[str, Any] = context) -> dict[str, Any]:
                return documenter.document(phase, context, output, timeout, feedback=feedback)

            operation = PaidOperation.DOCUMENTATION_REMEDIATION if feedback else PaidOperation.DOCUMENTATION
            result = self._agent_operation(state, phase, f"document-{label}", operation, output, write)
            purge_ephemeral_artifacts(workspace)
            outside = documentation.scope_violations(before, self.git.manifest(workspace), self.config)
            if outside:
                self.store.event(state, "documentation_scope_violation", phase=phase.number, paths=outside[:20])
                self._escalate(state, "DOC_SCOPE_VIOLATION", ", ".join(outside))
            checked = self._doc_gate_operation(state, phase, gate_runner, baseline, result,
                                               paths["gate"].with_name(f"DOC_GATE_RESULT-{label}.json"),
                                               f"doc-gate-{label}")
            self._stop_on_gate_environment_failure(state, checked["acceptance"])
            self._stop_on_generated_failure(state, checked["acceptance"])
            view = {"mode": mode, "result": result, "gates": checked}
            if checked["passed"]:
                return view
            if mode == "optional" and checked["acceptance"]["passed"]:
                # Optional never stops a phase on documentation gates. The failures go to the
                # reviewer and the audit trail instead.
                self.store.event(state, "documentation_gates_failed", phase=phase.number,
                                 gates=[item["gate"] for item in checked["documentation"]["failures"]])
                return view
            if passes >= documentation.max_attempts(self.config):
                self._ceiling_reached(state, phase, "DOCUMENTATION_ATTEMPTS_EXHAUSTED", "the limit on docs send-backs")
            feedback = json.dumps({"failed_gates": checked["documentation"]["failures"],
                                   "acceptance_failures": [] if checked["acceptance"]["passed"]
                                   else checked["acceptance"]["details"]}, indent=2)
            self._save_doc_feedback(paths, state.phase_attempts[key], f"{round_id}-{passes + 1}", feedback)
            state.documentation_attempts[key] = passes + 1
            self.store.event(state, "documentation_remediation", phase=phase.number, source="gates",
                             attempt=passes + 1)

    @staticmethod
    def _doc_feedback(paths: dict[str, Path], attempt: int, label: str) -> str | None:
        target = paths["result"].with_name(f"DOC_FEEDBACK-{attempt}-{label}.json")
        return target.read_text() if target.is_file() else None

    @staticmethod
    def _save_doc_feedback(paths: dict[str, Path], attempt: int, label: str, text: str) -> None:
        """Feedback for the documenter's next pass, kept on disk so a restart still hands it over.
        Keyed by attempt too: a fresh attempt must never inherit an earlier attempt's feedback."""
        paths["result"].with_name(f"DOC_FEEDBACK-{attempt}-{label}.json").write_text(text)

    def _doc_gate_operation(self, state: BuildState, phase: Phase, gate_runner: MechanicalGates,
                            baseline: dict[str, str], result: dict[str, Any], output: Path,
                            kind: str) -> dict[str, Any]:
        """The acceptance commands again (docs can break tests that read them), then the doc gates."""
        operation_id = f"phase-{phase.number}:{kind}:{state.phase_attempts[str(phase.number)]}"
        existing = state.operations.get(operation_id)
        if existing and existing.status == "completed":
            recorded = json.loads(Path(existing.output_path or output).read_text())
            return {name: recorded[name] for name in ("passed", "acceptance", "documentation")}
        if existing and existing.status in {"started", "unknown"}:
            self._escalate(state, "UNKNOWN_EXTERNAL_OPERATION", operation_id)
        operation = Operation(operation_id, "doc-gate", phase.number, status="started", output_path=str(output),
                              started_at=now())
        state.operations[operation_id] = operation
        self.store.event(state, "operation_started", operation=operation_id)
        workspace = Path(state.workspace or "")
        self._heartbeat_step(phase.number, kind)
        acceptance = self._run_gate(state, phase, gate_runner, operation)
        after = self.git.manifest(workspace)
        changed = sorted({path for path, digest in after.items() if baseline.get(path) != digest}
                         | {path for path in baseline if path not in after})
        base = state.base_sha or ""

        def base_text(path: str) -> str | None:
            try:
                shown = self.git._git("show", f"{base}:{path}", check=False)
            except UnicodeDecodeError:
                return None  # binary: no phrases to compare
            return shown.stdout if shown.returncode == 0 else None

        docs = documentation.run_gates(workspace, self.config, result, changed, base_text)
        self._heartbeat_step(phase.number, "process-result")
        value = {"passed": acceptance.passed and docs["passed"],
                 "acceptance": {"passed": acceptance.passed, "details": acceptance.details},
                 "documentation": docs}
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps({**self._metadata(state), **value}, indent=2, sort_keys=True) + "\n")
        operation.status, operation.output_digest, operation.completed_at = "completed", digest_file(output), now()
        self.store.event(state, "operation_completed", operation=operation_id)
        return value

    def verify_isolation(self) -> dict[str, Any]:
        if self.dry_run:
            raise IsolationError("dry-run cannot certify production isolation")
        problem = self._gate_tool_problem()
        if problem:
            raise IsolationError(problem)
        verify_backend(self.backend, self.control_root, self.root, self.runner)
        record = conformance_record(self.control_root, self.backend, self.anchor["snapshot_digest"])
        path = self.control_root / "isolation-conformance.json"
        path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        os.chmod(path, 0o600)
        return record

    def _run_debate(self, state: BuildState, phase: Phase, role_runner: RoleRunner, findings: list[dict[str, Any]],
                    evidence: dict[str, Any], number: int, result_path: Path) -> dict[str, Any]:
        """Turns until one side accepts the other's proposal, or the turns run out and the operator decides.

        Every turn is its own operation, so a restart replays the turns already taken from their
        outputs and resumes at the next one.
        """
        limit = max_turns(self.config)
        transcript: list[dict[str, Any]] = []
        previous: dict[str, Any] | None = None
        for turn in range(1, limit + 1):
            side = side_for_turn(turn)
            output = result_path.with_name(f"DEBATE_TURN-{number}-{turn}.json")
            prompt = turn_prompt(side, findings, evidence, transcript, turn, limit)

            def speak(timeout: float, side: str = side, prompt: str = prompt, output: Path = output,
                      previous: dict[str, Any] | None = previous) -> dict[str, Any]:
                value = role_runner.run(side, prompt, output, timeout, debate=True)
                validate_turn(value, findings, previous)
                return value

            value = self._agent_operation(state, phase, f"debate-{number}-turn-{turn}", PaidOperation.DEBATE_TURN,
                                          output, speak, role=side)
            project_history.capture_debate(state.phase_history, number, **{side: value["argument"]})
            transcript.append(transcript_entry(turn, side, value))
            if value["accept"] is not None and previous is not None:
                result = previous["proposal"]
                project_history.capture_debate(state.phase_history, number, result=result.get("decision"))
                result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
                self.store.event(state, "debate_outcome", phase=phase.number, debate=number, turns=turn,
                                 decided_by="agents", outcome=debate_outcome(result, "agents"))
                return result
            previous = value
        if not state.pending_debate or state.pending_debate.debate != number:
            state.pending_debate = DebateDecision(
                phase.number, state.phase_attempts[str(phase.number)], number, [item["id"] for item in findings],
                evidence["digest"], state.base_sha or "", state.governance_sha or "", state.generation,
                secrets.token_hex(16))
        state.pending_debate.state_generation = state.generation
        project_history.capture_debate(state.phase_history, number, result="The agents did not agree.")
        self._escalate(state, "DEBATE_AWAITING_DECISION", f"phase {phase.number}, debate {number}: {limit} turns "
                       "and no agreement")
        raise AssertionError("unreachable")

    def _unfinished_debate(self, state: BuildState, phase: Phase, paths: dict[str, Path]) -> int | None:
        """The number of this attempt's debate if it took turns but neither closed nor reached the operator."""
        number = state.debate_attempts.get(str(phase.number), 0)
        if not number or not debate_mode(self.config):
            return None
        if any(paths["debate"].with_name(f"{name}-{number}.json").is_file()
               for name in ("DEBATE_RESULT", "DEBATE_DECISION")):
            return None  # Settled, by the agents or by the operator.
        if state.pending_debate and state.pending_debate.debate == number and state.pending_debate.phase == phase.number:
            return None
        prefix = f"phase-{phase.number}:debate-{number}-turn-"
        attempt = f":{state.phase_attempts[str(phase.number)]}"
        started = any(key.startswith(prefix) and key.endswith(attempt) for key in state.operations)
        return number if started else None

    def _consume_debate_decision(self, state: BuildState, phase: Phase, codex: CodexAdapter, workspace: Path,
                                 paths: dict[str, Path], phase_result: dict[str, Any]) -> dict[str, Any]:
        """Act on the operator's ruling once, in the attempt the debate belonged to."""
        pending = state.pending_debate
        if (not pending or pending.answer is None or pending.phase != phase.number
                or pending.phase_attempt != state.phase_attempts[str(phase.number)]):
            return phase_result
        findings = [entry for entry in state.findings.values() if entry.get("id") in pending.finding_ids]
        result = operator_result(pending.answer, pending.text, strategic_findings(findings) or findings)
        project_history.capture_debate(state.phase_history, pending.debate, result=result["decision"],
                                       operator_answer=pending.answer)
        project_history.capture_dismissals(state.phase_history, result, findings)
        decision_path = paths["debate"].with_name(f"DEBATE_DECISION-{pending.debate}.json")
        decision_path.write_text(json.dumps({"answer": pending.answer, "text": pending.text, "result": result},
                                            indent=2, sort_keys=True) + "\n")
        if pending.answer == "code-stands":
            for entry in findings:
                entry["status"] = OPERATOR_ACCEPTED_STATUS
            state.pending_debate = None
            self.store.event(state, "debate_outcome", phase=phase.number, debate=pending.debate,
                             decided_by="operator", outcome=debate_outcome(result, "operator"), answer=pending.answer,
                             findings_closed=len(findings))
            return phase_result
        write_adr(paths["adr_proposal"], {"title": f"Phase {phase.number} decision", "debate_id": f"phase-{phase.number}",
                                          "governance_sha": state.governance_sha, "base_sha": state.base_sha,
                                          "evidence_digest": pending.evidence_digest, "finding_ids": pending.finding_ids,
                                          "decided_by": "operator"}, result)
        target = workspace / "decisions" / f"ADR-phase-{phase.number}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(paths["adr_proposal"].read_bytes())
        key = str(phase.number)
        remediation = state.remediation_attempts.get(key, 0)
        if remediation >= phase.max_remediation_attempts:
            self._ceiling_reached(state, phase, "REMEDIATION_ATTEMPTS_EXHAUSTED", "the limit on fix rounds for a recorded decision")
        state.remediation_attempts[key] = remediation + 1
        output = paths["result"].with_name(f"PHASE_RESULT-adr-decided-{pending.debate}.json")
        phase_result = self._agent_operation(state, phase, f"adr-decided-{pending.debate}", PaidOperation.REMEDIATION,
                                             output, lambda timeout: codex.implement(
                                                 phase, output, timeout, adr=paths["adr_proposal"].read_text()))
        state.pending_debate = None
        self.store.event(state, "debate_outcome", phase=phase.number, debate=pending.debate, decided_by="operator",
                         outcome=debate_outcome(result, "operator"), answer=pending.answer)
        return phase_result

    def _consume_interactive_debate_if_ready(self, state: BuildState, phase: Phase, codex: CodexAdapter,
                                             workspace: Path, paths: dict[str, Path],
                                             phase_result: dict[str, Any]) -> dict[str, Any]:
        request_path = paths["debate"].with_name("DEBATE_REQUEST.json")
        if not request_path.is_file():
            return phase_result
        request = json.loads(request_path.read_text())
        result_path = Path(request.get("output_path", ""))
        if not result_path.is_file():
            return phase_result
        if (request.get("phase") != phase.number or request.get("governance_sha") != state.governance_sha
                or request.get("base_sha") != state.base_sha):
            self._escalate(state, "STALE_DEBATE_RESULT", "interactive debate binding mismatch")
        result = json.loads(result_path.read_text()); validate_debate_result(result)
        if result["status"] != "agreement":
            self._escalate(state, "DEBATE_UNRESOLVED", result["status"])
        project_history.capture_dismissals(state.phase_history, result, request["findings"])
        paths["adr_proposal"].parent.mkdir(parents=True, exist_ok=True)
        decided_by = "operator" if result["human_decisions"][:1] and result["human_decisions"][0] in OPERATOR_ANSWERS else "agents"
        write_adr(paths["adr_proposal"], {"title": f"Phase {phase.number} decision", "decided_by": decided_by,
                  "debate_id": f"phase-{phase.number}", "governance_sha": state.governance_sha,
                  "base_sha": state.base_sha, "evidence_digest": request["evidence_digest"],
                  "finding_ids": [item["id"] for item in request["findings"]]}, result)
        target = workspace / "decisions" / f"ADR-phase-{phase.number}.md"
        target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(paths["adr_proposal"].read_bytes())
        operation = next((item for item in state.operations.values()
                          if item.kind.startswith("debate-") and item.phase == phase.number
                          and item.output_path == str(result_path)), None)
        if operation:
            number = int(operation.kind.removeprefix("debate-"))
            project_history.capture_debate(state.phase_history, number, result=result.get("decision"))
            operation.status, operation.output_digest, operation.completed_at = "completed", digest_file(result_path), now()
            self.store.event(state, "interactive_debate_consumed", operation=operation.id,
                             evidence_digest=request["evidence_digest"])
        key = str(phase.number); remediation = state.remediation_attempts.get(key, 0) + 1
        if remediation > phase.max_remediation_attempts:
            self._ceiling_reached(state, phase, "REMEDIATION_ATTEMPTS_EXHAUSTED", "the limit on fix rounds for a recorded decision")
        state.remediation_attempts[key] = remediation
        output = paths["result"].with_name(f"PHASE_RESULT-adr-resume-{remediation}.json")
        return self._agent_operation(state, phase, f"adr-resume-{remediation}", PaidOperation.REMEDIATION,
                                     output, lambda timeout: codex.implement(
                                         phase, output, timeout, adr=paths["adr_proposal"].read_text()))


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(prog="buildctl")
    result.add_argument("--dry-run", action="store_true")
    result.add_argument("--repo", help="governed repository (default: Git toplevel of the current directory)")
    result.add_argument("--request-id", help="caller request identity for a command that changes state: "
                                             "recorded before it acts, never run twice")
    commands = result.add_subparsers(dest="command", required=True)
    from .supervisor.lesson_approval import add_approval_commands
    from .supervisor.lesson_projects import add_project_commands
    from .supervisor.lesson_promotion import add_promotion_commands

    lessons = commands.add_parser("lessons", help="manage lessons and project build history")
    lesson_commands = lessons.add_subparsers(dest="lesson_command", required=True)
    lesson_list = lesson_commands.add_parser("list", help="list the lessons in a folder")
    lesson_list.add_argument("--json", action="store_true", help="write lesson measurements as JSON")
    lesson_show = lesson_commands.add_parser("show", help="show a lesson by id")
    lesson_show.add_argument("id")
    for command in (lesson_list, lesson_show):
        command.add_argument("--repo", dest="lessons_folder", help="read this lessons folder directly")
    add_approval_commands(lesson_commands)
    add_project_commands(lesson_commands)
    add_promotion_commands(lesson_commands)
    lesson_commands.add_parser("draft", help="draft lessons from repeated paid fix rounds")
    lesson_commands.add_parser("history", help="show this project's build history by machine")
    lesson_commands.add_parser("backfill", help="record missing build history from this machine's state")
    lesson_commands.add_parser("sync", help="copy shared lessons at the configured commit")
    lesson_commands.add_parser("status", help="check the shared lesson copy and source")
    bootstrap = commands.add_parser("bootstrap")
    commands.add_parser("start")
    run = commands.add_parser("run"); run.add_argument("--until")
    costs = commands.add_parser("costs", help="show flat reservations and agent-reported usage by phase")
    costs.add_argument("--json", action="store_true", help="write one JSON cost report")
    costs.add_argument("--details", action="store_true", help="include per-call and budget details with --json")
    commands.add_parser("status"); commands.add_parser("pause"); commands.add_parser("resume")
    retry = commands.add_parser("retry"); retry.add_argument("--authorize-extra-attempt", action="store_true")
    retry.add_argument("--nonce")
    retry.add_argument("--extra-phase-cost-usd", type=float, metavar="AMOUNT")
    phase = commands.add_parser("phase"); phase.add_argument("number", type=int)
    approve = commands.add_parser("approve"); approve.add_argument("--nonce", required=True)
    reconcile = commands.add_parser("reconcile"); reconcile.add_argument("--operation", required=True)
    reject = commands.add_parser("reject", help="discard a committed phase that has not merged; a fresh attempt redoes it")
    reject.add_argument("--phase", type=int, required=True)
    reject.add_argument("--confirm", type=int, required=True, help="type the phase number again")
    reject.add_argument("--reason", default="", help="why, for the audit log")
    reopen = commands.add_parser("reopen", help="take a completed phase back for a fresh attempt")
    reopen.add_argument("--phase", type=int, required=True)
    reopen.add_argument("--confirm", type=int, required=True, help="type the phase number again")
    reconcile.add_argument("--action", choices=("accept-output", "authorize-retry"), required=True)
    trust = commands.add_parser("trust"); trust_sub = trust.add_subparsers(dest="trust_command", required=True)
    init = trust_sub.add_parser("init"); init.add_argument("--to", required=True); init.add_argument("--confirm", required=True)
    trust_sub.add_parser("show")
    isolation = commands.add_parser("isolation"); isolation_sub = isolation.add_subparsers(dest="isolation_command", required=True)
    isolation_sub.add_parser("verify")
    auth = commands.add_parser("auth"); auth_sub = auth.add_subparsers(dest="auth_command", required=True)
    auth_sub.add_parser("check")
    commands.add_parser("validate")
    release_check = commands.add_parser("release-check", help="show the host release check for the build branch")
    release_check.add_argument("--json", action="store_true", help="include the result status as JSON")
    commands.add_parser("inspect", help="the full read model as JSON: state, phases, trust, levers")
    audit = commands.add_parser("audit", help="audit events after a sequence number, as JSON")
    audit.add_argument("--after", type=int, default=0); audit.add_argument("--limit", type=int, default=500)
    audit.add_argument("--request", help="only the events a --request-id request caused")
    request = commands.add_parser("request", help="what became of a --request-id request")
    request_sub = request.add_subparsers(dest="request_command", required=True)
    request_sub.add_parser("show").add_argument("id")
    debate = commands.add_parser("debate", help="answer a debate the agents could not settle")
    debate_sub = debate.add_subparsers(dest="debate_command", required=True)
    decide = debate_sub.add_parser("decide"); decide.add_argument("--nonce", required=True)
    decide.add_argument("--answer", choices=("finding-stands", "code-stands", "own"), required=True)
    decide.add_argument("--text", default="", help="your decision (required for --answer own) or a note")
    evidence = commands.add_parser("evidence", help="receipts of what agents did: show, verify, prune")
    evidence_sub = evidence.add_subparsers(dest="evidence_command", required=True)
    evidence_show = evidence_sub.add_parser("show"); evidence_show.add_argument("commit")
    evidence_verify = evidence_sub.add_parser("verify"); evidence_verify.add_argument("commit")
    evidence_verify.add_argument("--records", help="directory of full records (default: this machine's, if any)")
    evidence_prune = evidence_sub.add_parser("prune"); evidence_prune.add_argument("--phase", type=int, required=True)
    evidence_prune.add_argument("--confirm", type=int, required=True, help="type the phase number again")
    skill = commands.add_parser("skills", help="copy installed agent skills into the repository and keep them in step")
    skill_sub = skill.add_subparsers(dest="skills_command", required=True)
    skill_add = skill_sub.add_parser("add", help="copy an installed skill folder into skills/<name>/")
    skill_add.add_argument("source", help="the installed skill folder, e.g. ~/.claude/skills/impeccable")
    skill_add.add_argument("--name", help="the skill's name in this repository (default: its SKILL.md name)")
    skill_add.add_argument("--exclude", action="append", default=[],
                           help="a glob inside the skill to leave out, e.g. 'scripts/bin/*' (repeatable)")
    skill_sub.add_parser("status", help="each declared skill, and whether its installed source has moved on")
    skill_sync = skill_sub.add_parser("sync", help="re-copy a skill from the source it was added from")
    skill_sync.add_argument("name")
    return result


def resolve_repository(value: str | None, runner: Any = subprocess.run) -> Path:
    """The governed repository: explicit, or the Git toplevel containing the working directory.

    The supervisor is installed separately from what it governs, so the repository can no
    longer be inferred from where this file lives. It must be the toplevel itself: a nested
    path would shift every governed path the trust snapshot is keyed on.
    """
    start = Path(value).resolve() if value else Path.cwd()
    result = runner(["git", "-C", str(start), "rev-parse", "--show-toplevel"], text=True, capture_output=True)
    if result.returncode:
        raise ValueError(f"not inside a Git repository: {start}")
    toplevel = Path(result.stdout.strip()).resolve()
    if value and toplevel != start:
        raise ValueError(f"--repo must name the repository toplevel ({toplevel}), not {start}")
    return toplevel


def evidence_command(args: argparse.Namespace, root: Path, control_root: Path) -> int:
    """Runs on any clone: reading receipts needs no trust, sandbox or control root."""
    if args.evidence_command == "show":
        manifest = evidence_show(root, args.commit)
        print(json.dumps(manifest, indent=2, sort_keys=True) if manifest else NO_RECEIPT)
        return 0 if manifest else 1
    if args.evidence_command == "verify":
        records = Path(args.records) if args.records else control_root / "records"
        report = evidence_verify(root, args.commit, records if records.is_dir() else None)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["status"].startswith("verified") else 1
    if args.phase != args.confirm:
        raise ValueError("--confirm must repeat the phase number")
    store = StateStore(control_root)
    with store.lock():
        state = store.load()
        if state.current_phase == args.phase:
            raise ValueError(f"phase {args.phase} is in progress; its records are still evidence for it")
        result = prune_records(control_root, args.phase)
        store.event(state, "evidence_pruned", **result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def request_command(args: argparse.Namespace, control_root: Path) -> int:
    """Read-only, needs no trust: a caller recovering after a crash must be able to ask."""
    store = StateStore(control_root)
    record = requests.lookup(store.load(), args.id) if store.path.exists() else None
    if record is None:
        print(json.dumps({"request_id": args.id, "status": "not_accepted",
                          "contract_version": requests.CONTRACT_VERSION}, indent=2, sort_keys=True))
        return 1
    print(json.dumps(record, indent=2, sort_keys=True))
    return 0


ERRORS = (ConfigurationError, AgentError, GitSafetyError, LimitExceeded, HumanEscalation, IsolationError,
          ReviewValidationError, RuntimeError, StateConflict, SupervisorLocked, TrustError, ValueError)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    request: tuple[StateStore, str] | None = None

    def settle(outcome: str, code: str | None, detail: str | None) -> None:
        if request is None:
            return
        try:
            requests.finish(request[0], request[1], outcome, code, detail)
        except Exception as exc:  # The command's own result still stands; the request stays accepted.
            print(f"buildctl: request {request[1]} outcome not recorded: {redact(str(exc), limit=200)}",
                  file=sys.stderr)

    try:
        if args.command == "lessons":
            from .supervisor.lesson_approval import COMMANDS, approval_command
            from .supervisor.lesson_cli import lessons_command

            if args.request_id is not None:
                raise ValueError("--request-id applies only to commands that change build state")
            if args.lesson_command == "projects":
                from .supervisor.lesson_projects import projects_command

                return projects_command(args, resolve_repository(args.repo))
            if args.lesson_command in {"promote", "suggestions"}:
                from .supervisor.lesson_promotion import promotion_command

                return promotion_command(args, resolve_repository, control_root_for)
            if args.lesson_command == "practice" and args.practice_command == "import":
                from .supervisor.practice_import import import_command

                return import_command(args, resolve_repository, control_root_for, Supervisor)
            if args.lesson_command == "draft":
                root = resolve_repository(args.repo)
                control_root = control_root_for(root)
                trust = TrustStore(root, control_root)
                if not trust.anchor_path.exists():
                    config = load_config(root / "build.yaml")
                    if draft_settings(config) is None:
                        print("Lesson drafting is off.")
                        return 0
                supervisor = Supervisor(root, control_root=control_root, dry_run=args.dry_run)
                if draft_settings(supervisor.config) is None:
                    print("Lesson drafting is off.")
                    return 0
                if args.dry_run:
                    print("Dry run. No lesson drafts were requested.")
                    return 0
                count = supervisor.draft_lessons()
                print(f"Saved {count} lesson draft(s) in {control_root / 'lessons'}.")
                return 0
            if args.lesson_command in {"sync", "status"}:
                from .supervisor.shared_lessons import show_shared_status, sync_shared

                root = resolve_repository(args.repo)
                if args.lesson_command == "sync":
                    sync_shared(root, control_root_for(root), dry_run=args.dry_run)
                else:
                    show_shared_status(root)
                return 0
            if args.lesson_command in {"history", "backfill"}:
                root = resolve_repository(args.repo)
                control_root = control_root_for(root)
                config_path = root / "build.yaml"
                config = load_config(config_path) if config_path.is_file() else {}
                git = GitManager(root, config)
                if args.lesson_command == "history":
                    from .supervisor.history_read import show_history

                    show_history(git)
                else:
                    from .supervisor.history_backfill import backfill

                    count = backfill(git, control_root, config)
                    print(f"Recorded build history for {count} phase(s)." if count else "No missing build history.")
                return 0
            if args.lesson_command in COMMANDS:
                return approval_command(args, resolve_repository, control_root_for)
            return lessons_command(args, resolve_repository)
        root = resolve_repository(args.repo)
        control_root = control_root_for(root)
        if args.request_id is not None:
            requests.validate_request_id(args.request_id)
            if not requests.is_mutating(args):
                raise ValueError("--request-id applies only to commands that change build state")
            if args.dry_run:
                raise ValueError("--request-id cannot be combined with --dry-run")
            store = StateStore(control_root)
            prior = requests.accept(store, args.request_id, args.command, requests.arguments(args))
            if prior is not None:
                print(json.dumps({"duplicate": True, "request": prior}, indent=2, sort_keys=True))
                return requests.exit_code(prior)
            request = (store, args.request_id)
        with request_scope(request[1] if request else None):
            code = dispatch(args, root, control_root)
        settle("ok" if code == 0 else "error", None if code == 0 else f"EXIT_{code}", None)
        return code
    except HumanEscalation as exc:
        settle("escalated", str(exc), None)
        print(f"buildctl: {redact(str(exc), limit=500)}", file=sys.stderr)
        return 2
    except ERRORS as exc:
        settle("error", type(exc).__name__, str(exc))
        print(f"buildctl: {redact(str(exc), limit=500)}", file=sys.stderr)
        return 2
    except Exception as exc:
        settle("error", "UNEXPECTED_FAILURE", str(exc))
        print(f"buildctl: UNEXPECTED_FAILURE: {redact(str(exc), limit=500)}", file=sys.stderr)
        return 2


def skills_command(args: argparse.Namespace, root: Path) -> int:
    """Skills enter a build as committed, governed files. These commands only touch the worktree:
    committing and trusting again stay the operator's acts."""
    try:
        declared_config = json.loads((root / "build.yaml").read_text())
    except (OSError, ValueError):
        declared_config = {}
    if args.skills_command == "add":
        result = skills.add(root, Path(args.source), args.name, args.exclude)
        print(f"Copied {result['source']} to {result['path']}/ ({result['digest'][:12]}).")
        if result["renamed"]:
            print(f"warning: SKILL.md says another name; set its front matter to name: {result['name']}")
        print("next: declare it in build.yaml under \"skills\", list it in a role's or a phase's skills,\n"
              "      then commit and run buildctl trust init on that commit.")
        return 0
    if args.skills_command == "status":
        rows = skills.status(root, declared_config)
        if not rows:
            print("build.yaml declares no skills.")
        for row in rows:
            print(f"{row['name']:<24} {row['state']:<22} {row['path']}" + (f"  from {row['source']}" if row["source"] else ""))
        return 0
    result = skills.sync(root, declared_config, args.name)
    print(f"Re-copied {result['name']} from {result['source']} ({result['digest'][:12]}). "
          "Review the change, commit it and run buildctl trust init.")
    return 0


def dispatch(args: argparse.Namespace, root: Path, control_root: Path) -> int:
    if args.command == "trust":
        trust = TrustStore(root, control_root)
        if args.trust_command == "init":
            store = StateStore(control_root)
            with store.lock(record_owner=False):
                state = store.load()
                previous = trust.previous_anchor()
                anchor = trust.initialize(args.to, args.confirm)
                print(json.dumps(anchor, indent=2))
                record_repository(control_root, root)
                pending = state.pending_approval
                if pending and trust.lesson_checkpoint_pin(previous, anchor, pending.tree_hash):
                    levers.reissue_checkpoint(store, state, trust.commit_tree(args.to), anchor)
                    print(f"Approve the updated checkpoint for phase {pending.phase} to continue.", file=sys.stderr)
                elif pending:
                    print(f"buildctl: warning: {pending.checkpoint} for phase {pending.phase} is waiting for approval. "
                          "If this commit changed the repository, run `buildctl retry` to reissue it, then approve; "
                          "for a merge checkpoint whose phase should not land, `buildctl reject`.", file=sys.stderr)
        else: print(json.dumps(trust.load(), indent=2))
        return 0
    if args.command == "validate":
        trust = TrustStore(root, control_root)
        if trust.anchor_path.is_file():
            config = trust.config(); source = "trusted snapshot"
        else:
            config = load_config(root / "build.yaml"); source = "untrusted worktree (trust not initialized)"
        print(f"build.yaml: valid ({len(config['phases'])} phases; {source})")
        if config.get("specialists"):
            for phase in config["phases"]:
                picks = phase.get("specialists", [])
                print(f"Phase {phase['number']} specialists" + ("" if picks else " (none)"))
                for pick in picks:
                    print(f"  {pick['name']} ({pick['reason']})")
        for warning in documentation.warnings(config):
            print(f"warning: {warning}")
        note = same_cli_note(config["roles"])
        if note:
            print(f"note: {note}")
        return 0
    if args.command == "release-check":
        from .supervisor.release_check import read_release_check

        result = read_release_check(root, control_root)
        print(json.dumps(result) if args.json else result["message"])
        return 0
    if args.command == "inspect":
        print(json.dumps(inspect_build(root, control_root), indent=2, sort_keys=True)); return 0
    if args.command == "audit":
        print(json.dumps(audit_events(control_root, args.after, args.limit, request=args.request),
                         indent=2, sort_keys=True)); return 0
    if args.command == "costs":
        trust = TrustStore(root, control_root)
        try:
            rates = trust.config().get("operation_cost_usd", {}) if trust.anchor_path.is_file() else {}
        except TrustError:
            rates = {}
        if args.json:
            print(json.dumps(cost_report(control_root, rates, details=args.details), default=float))
        else:
            print_costs(control_root, rates)
        return 0
    if args.command == "request":
        return request_command(args, control_root)
    if args.command == "evidence":
        return evidence_command(args, root, control_root)
    if args.command == "skills":
        return skills_command(args, root)
    if args.command == "auth":
        if args.auth_command != "check":
            raise ValueError("unknown auth command")
        try:
            auth_config = load_config(root / "build.yaml")
            print(json.dumps(AuthPreflight(config=auth_config).check(), indent=2, sort_keys=True))
            return 0
        except AuthenticationRequired as exc:
            print(json.dumps({"status": "AUTHENTICATION_REQUIRED", "provider": exc.provider,
                              "remediation": exc.command}, indent=2, sort_keys=True))
            return 2
    if args.command in {"start", "run", "phase", "resume"}:
        require_lesson_pin(control_root, TrustStore(root, control_root).previous_anchor())
    supervisor = Supervisor(root, dry_run=args.dry_run)
    if args.command == "isolation":
        print(json.dumps(supervisor.verify_isolation(), indent=2, sort_keys=True)); return 0
    if args.command == "bootstrap": supervisor.bootstrap()
    elif args.command in {"start", "run"}:
        supervisor.bootstrap(); supervisor.run(until=resolve_until(supervisor.config, getattr(args, "until", None)))
    elif args.command == "phase": supervisor.bootstrap(); supervisor.run(only=args.number)
    elif args.command == "status": print(json.dumps(supervisor.status(), indent=2, sort_keys=True))
    elif args.command == "pause": supervisor.pause()
    elif args.command == "resume": supervisor.resume()
    elif args.command == "retry": supervisor.retry(args.authorize_extra_attempt, args.nonce, args.extra_phase_cost_usd)
    elif args.command == "approve": supervisor.approve(args.nonce)
    elif args.command == "debate": supervisor.decide_debate(args.answer, args.text, args.nonce)
    elif args.command == "reconcile": supervisor.reconcile(args.operation, args.action)
    elif args.command == "reject":
        if args.phase != args.confirm:
            raise ValueError("--confirm must repeat the phase number")
        supervisor.reject(args.phase, args.reason)
    elif args.command == "reopen":
        if args.phase != args.confirm:
            raise ValueError("--confirm must repeat the phase number")
        supervisor.reopen(args.phase)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
