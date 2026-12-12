"""Which actions the supervisor will accept right now, and the conditions that decide it.

The predicates here are the ones `Supervisor.retry`, `approve`, `reconcile`, `pause`, `resume`
and `run` enforce, so a front end that renders levers from this module cannot offer an action
the kernel would refuse, or hide one it would take. The kernel still re-checks everything when
the command runs; this is the explanation, not the enforcement.

A lever's `confirm` names the evidence the operator must type before a front end runs it. The
nonce is never typed: the front end submits the nonce it displayed, so an approval made against
state that has since moved is refused by the kernel.
"""
from __future__ import annotations

import secrets
from typing import Any

from .budget import PHASE_COST_LIMIT
from .state import ApprovalRequirement, BuildState, StateStore

# A lever keeps its number whatever state the build is in, like a lever in a signal-box frame.
# Start and its stale-run form share a lever; so do the two forms of retry.
LEVER_NUMBERS = {"start": 1, "recover": 1, "pause": 2, "resume": 3, "approve": 4, "retry": 5, "grant": 5,
                 "reconcile-accept": 6, "reconcile-retry": 7, "trust": 8, "isolation": 9, "auth": 10,
                 "bootstrap": 11, "decide": 12, "reject": 13}

REMEDIATION_NO_PROGRESS = "REMEDIATION_NO_PROGRESS"

STOPPED_STATUSES = frozenset({"human_escalation", "failed"})
# Stops that wait for a human by design. They are not failures: they show at caution, not
# danger, and never count toward `max_consecutive_failures`.
WAITING_CODES = frozenset({"CHECKPOINT_REQUIRED", "DEBATE_REQUIRES_HUMAN", "DEBATE_AWAITING_DECISION",
                           "PHASE_BLOCKED", PHASE_COST_LIMIT})
UNRUNNABLE_STATUSES = frozenset({"paused", "human_escalation", "failed", "running"})


def is_stopped(state: BuildState) -> bool:
    return state.status in STOPPED_STATUSES


def is_waiting(state: BuildState) -> bool:
    return is_stopped(state) and state.escalation_code in WAITING_CODES


def can_pause(state: BuildState) -> bool:
    return state.status in {"running", "idle"}


def can_resume(state: BuildState) -> bool:
    return state.status == "paused"


def unknown_operations(state: BuildState) -> list[str]:
    return [key for key, value in state.operations.items() if value.status == "unknown"]


def offers_extra_attempt(code: str | None) -> bool:
    return bool(code and (code.endswith("_EXHAUSTED") or code == REMEDIATION_NO_PROGRESS))


def is_ceiling(state: BuildState) -> bool:
    return offers_extra_attempt(state.escalation_code)


def decision_generation(state: BuildState) -> int:
    """The generation a human decision is checked against: request bookkeeping excluded."""
    return state.generation - state.trailing_request_saves


def grant_matches(state: BuildState) -> bool:
    """The grant in state names this phase, this ceiling and the attempt that hit it."""
    grant = state.extra_attempt_grant
    return bool(grant and grant.phase == state.current_phase and grant.ceiling_code == state.escalation_code
                and grant.attempt_generation == decision_generation(state) - 1)


def approval_is_current(state: BuildState) -> bool:
    requirement = state.pending_approval
    return bool(requirement) and requirement.state_generation == decision_generation(state) - 1


def is_awaiting_decision(state: BuildState) -> bool:
    pending = state.pending_debate
    if not pending or pending.answer is not None:
        return False
    if pending.interactive:
        return state.escalation_code == "DEBATE_REQUIRES_HUMAN"
    return state.escalation_code == "DEBATE_AWAITING_DECISION"


def decision_is_current(state: BuildState) -> bool:
    """The decision answers the debate as it stopped: same generation, phase attempt, base and governance."""
    pending = state.pending_debate
    return bool(pending) and (pending.state_generation == decision_generation(state) - 1
                              and pending.phase_attempt == state.phase_attempts.get(str(pending.phase))
                              and pending.base_sha == (state.base_sha or "")
                              and pending.governance_sha == (state.governance_sha or ""))


def approval_scope_holds(state: BuildState, tree_hash: str | None) -> bool:
    requirement = state.pending_approval
    if not requirement:
        return False
    attempt = state.phase_attempts.get(str(requirement.phase), 0)
    return attempt == requirement.phase_attempt and tree_hash == requirement.tree_hash


def checkpoint_is_stale(state: BuildState, tree_hash: str | None) -> bool:
    """A pending checkpoint that approve would refuse: the repository moved under it, or the state
    generation did (another command saved state while it waited). `retry` reissues it."""
    return bool(state.pending_approval) and (not approval_scope_holds(state, tree_hash)
                                             or not approval_is_current(state))


def reissue_checkpoint(store: StateStore, state: BuildState, tree_hash: str,
                       anchor: dict[str, Any] | None) -> None:
        old = state.pending_approval
        governance = state.governance_sha or ""
        if state.phase_step != "committed" and not state.workspace and anchor:
            state.governance_sha = governance = anchor["governance_sha"]
            state.snapshot_digest = anchor["snapshot_digest"]
        state.pending_approval = ApprovalRequirement(
            old.checkpoint, old.phase, state.phase_attempts.get(str(old.phase), old.phase_attempt),
            tree_hash, governance, state.generation, secrets.token_hex(16))
        state.escalation_code, state.status = "CHECKPOINT_REQUIRED", "human_escalation"
        state.escalation_detail = old.checkpoint
        store.event(state, "checkpoint_reissued", checkpoint=old.checkpoint, phase=old.phase,
                         previous_tree=old.tree_hash, tree=state.pending_approval.tree_hash)


def can_reject(state: BuildState) -> bool:
    """A committed phase that has not integrated, with the build stopped."""
    return state.phase_step == "committed" and state.current_phase is not None and is_stopped(state)


# How a build status reads on screen. The status values themselves never change.
STATUS_WORDS = {"idle": "ready", "running": "running", "paused": "paused", "human_escalation": "stopped",
                "failed": "failed", "complete": "finished"}


# How a limit reads on screen. The codes themselves never change.
LIMIT_WORDS = {"PHASE_ATTEMPTS_EXHAUSTED": "try limit", "REMEDIATION_ATTEMPTS_EXHAUSTED": "fix-round limit",
               REMEDIATION_NO_PROGRESS: "last fix round left the same failures",
               "SEMANTIC_REVIEW_ATTEMPTS_EXHAUSTED": "review limit",
               "REVIEW_FORMAT_ATTEMPTS_EXHAUSTED": "limit on unreadable reviews",
               "DOCUMENTATION_ATTEMPTS_EXHAUSTED": "docs send-back limit"}


def limit_words(code: str | None) -> str:
    return LIMIT_WORDS.get(code or "", (code or "").replace("_", " ").lower())


def status_words(state: BuildState) -> str:
    return f"the build is {STATUS_WORDS.get(state.status, state.status)}"


def _condition(identifier: str, label: str, held: bool | None, detail: str = "") -> dict[str, Any]:
    # held is None when the kernel only learns the answer at call time (agent CLI login).
    return {"id": identifier, "label": label, "held": held, "detail": detail}


def _lever(action: str, label: str, argv: list[str], conditions: list[dict[str, Any]], *,
           confirm: dict[str, Any] | None = None, detached: bool = False, spends: bool = False,
           summary: str = "") -> dict[str, Any]:
    return {"action": action, "number": LEVER_NUMBERS[action], "label": label, "argv": argv, "summary": summary,
            "enabled": all(item["held"] is not False for item in conditions),
            "conditions": conditions, "confirm": confirm, "detached": detached, "spends": spends}


def levers(state: BuildState, facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Every lever, enabled or locked, with the interlocking that decides it.

    `facts` carries what state alone cannot: trust, isolation, bootstrap, lock, budget, the
    current tree hash, the remaining phases and the commit a trust init would pin.
    """
    trusted = facts["trust_ok"]
    fresh = facts["isolation_fresh"]
    bootstrapped = facts["bootstrapped"]
    lock_free = not facts["lock_held"]
    budget_ok = facts["budget_ok"]
    unknown = unknown_operations(state)
    result: list[dict[str, Any]] = []

    trust_condition = _condition("trust", "This buildctl and the pinned commit match", trusted,
                                 facts.get("trust_detail", ""))
    isolation_condition = _condition("isolation", "Sandbox checked in the last 24 hours", fresh,
                                     facts.get("isolation_detail", ""))
    lock_condition = _condition("lock", "No other buildctl command is running", lock_free,
                                facts.get("lock_detail", ""))

    stale_run = state.status == "running" and lock_free
    run_conditions = [
        trust_condition, isolation_condition, lock_condition,
        _condition("status", "The build is ready to run", state.status not in UNRUNNABLE_STATUSES or stale_run,
                   status_words(state)),
        _condition("remaining", "Phases remain to run", bool(facts["remaining_phases"]),
                   f"{len(facts['remaining_phases'])} remaining"),
        _condition("budget", "Today's budget covers the next call", budget_ok, facts.get("budget_detail", "")),
        _condition("auth", "Both agent CLIs are logged in", None, "checked when each agent call starts"),
    ]
    if stale_run:
        result.append(_lever("recover", "Recover the dead run", ["start"], run_conditions[:3],
                             detached=True, summary="The last run died while it held the build. Starting "
                             "again marks its unfinished agent calls and stops so you can settle each one."))
    else:
        result.append(_lever("start", "Start", ["start"], run_conditions, detached=True, spends=True,
                             summary="Run every unfinished phase in order. It keeps "
                             "running if you close the console."))

    # Pause takes the state lock like every command, so it cannot interrupt a run in progress.
    result.append(_lever("pause", "Pause", ["pause"], [
        lock_condition, _condition("status", "The build is running or ready", can_pause(state), status_words(state))],
        summary="Stop starting new work. An agent call already running finishes."))
    result.append(_lever("resume", "Resume", ["resume"], [
        lock_condition, _condition("status", "The build is paused", can_resume(state), status_words(state))],
        summary="Let new work start again."))

    requirement = state.pending_approval
    if requirement:
        tree = facts.get("tree_hash")
        result.append(_lever("approve", "Approve checkpoint", ["approve", "--nonce", requirement.nonce], [
            lock_condition,
            _condition("pending", "A checkpoint is waiting", True, requirement.checkpoint),
            _condition("current", "Nothing has changed since the checkpoint was set", approval_is_current(state),
                       f"set at state version {requirement.state_generation + 1}, now {decision_generation(state)}"),
            _condition("tree", "The files are the ones you're approving", approval_scope_holds(state, tree),
                       f"expected {requirement.tree_hash[:12]}, found {(tree or 'unknown')[:12]}"),
        ], confirm={"kind": "tree_hash", "value": requirement.tree_hash, "length": 7,
                    "prompt": "Type the first 7 characters of the tree hash you looked at"},
            summary=f"Approve {requirement.checkpoint} for phase {requirement.phase}, attempt {requirement.phase_attempt}."))

    debate = state.pending_debate
    if debate and is_awaiting_decision(state):
        # The answer is part of the lever: the front end adds --answer and --text from its form.
        result.append(_lever("decide", "Decide the debate", ["debate", "decide", "--nonce", debate.nonce], [
            lock_condition,
            _condition("waiting", "A debate is waiting for your decision", True,
                       f"phase {debate.phase}, debate {debate.debate}"),
            _condition("current", "Nothing has changed since the debate stopped", decision_is_current(state),
                       f"stopped at state version {debate.state_generation + 1}, now {decision_generation(state)}"),
        ], summary=(f"The review sent {len(debate.finding_ids)} finding(s) in phase {debate.phase} to a debate. "
                    if debate.interactive else
                    f"The agents did not agree on {len(debate.finding_ids)} finding(s) in phase {debate.phase}. ")
                   + "Rule on them. The same try picks up with your answer."))

    stopped = is_stopped(state) and not requirement
    if is_ceiling(state):
        grant = state.extra_attempt_grant
        repeated = state.escalation_code == REMEDIATION_NO_PROGRESS
        result.append(_lever(
            "grant", "Allow one extra try",
            ["retry", "--authorize-extra-attempt", "--nonce", grant.nonce if grant else ""], [
                lock_condition,
                _condition("stopped", "The phase stopped after a fix round" if repeated else "The phase hit a limit",
                           stopped, limit_words(state.escalation_code)),
                _condition("reconciled", "No agent call is left unfinished", not unknown,
                           f"{len(unknown)} unfinished" if unknown else ""),
                _condition("grant", "The extra try is for this phase and this stop", grant_matches(state),
                           f"phase {grant.phase}, {limit_words(grant.ceiling_code)}" if grant else "no extra try offered"),
            ], confirm={"kind": "phase", "value": str(state.current_phase), "length": None,
                        "prompt": "Type the phase number to pay for one more try"},
            spends=True, summary=("Fix the cause, then pay for one more try." if repeated
                                  else "Pay for one more try past the limit. It's used up when that try starts.")))
    elif requirement and is_stopped(state) and checkpoint_is_stale(state, facts.get("tree_hash")):
        result.append(_lever("retry", "Reissue checkpoint", ["retry"], [
            lock_condition,
            _condition("stale", "The files changed after this checkpoint was set", True,
                       f"set on {requirement.tree_hash[:12]}, now {(facts.get('tree_hash') or 'unknown')[:12]}"),
        ], summary="Point the checkpoint at the files as they are now. Then look at "
                   "what changed and approve."))
    elif state.escalation_code != PHASE_COST_LIMIT:
        result.append(_lever("retry", "Retry", ["retry"], [
            lock_condition,
            _condition("stopped", "The build stopped on something a retry can fix", stopped,
                       "a checkpoint needs approval, not a retry" if requirement else status_words(state)),
            _condition("reconciled", "No agent call is left unfinished", not unknown,
                       f"{len(unknown)} unfinished" if unknown else ""),
        ], summary="Start a fresh try of the stopped phase."))
    if can_reject(state):
        number = state.current_phase
        result.append(_lever("reject", "Reject phase", ["reject", "--phase", str(number), "--confirm", str(number)], [
            lock_condition,
            _condition("committed", "The phase is committed but not merged", True,
                       state.active_branch or f"build/phase-{number}"),
        ], confirm={"kind": "phase", "value": str(number), "length": None,
                    "prompt": "Type the phase number to throw away its commit and start a fresh try"},
            spends=True, summary="Throw away this phase's commit without merging it. The branch is kept with a "
                                 "-rejected name, and the next run starts a fresh try from the build's branch."))

    for operation_id in unknown:
        operation = state.operations[operation_id]
        output = facts.get("operation_outputs", {}).get(operation_id, False)
        base = [lock_condition, _condition("unknown", "It may or may not have finished", True, operation_id)]
        result.append(_lever("reconcile-accept", "Keep its output", ["reconcile", "--operation", operation_id,
                                                                    "--action", "accept-output"],
                             base + [_condition("output", "The call left an output file", bool(output),
                                                "found" if output else "no output on disk")],
                             confirm={"kind": "operation", "value": operation.kind, "length": None,
                                      "prompt": f"Type {operation.kind} to keep this output as the call's result"},
                             summary="Treat this agent call as finished, using the output it left."))
        result.append(_lever("reconcile-retry", "Run it again", ["reconcile", "--operation", operation_id,
                                                                     "--action", "authorize-retry"], base,
                             confirm={"kind": "operation", "value": operation.kind, "length": None,
                                      "prompt": f"Type {operation.kind} to throw it away and pay for a new call"},
                             spends=True, summary="Mark this agent call failed so the next run calls the agent again."))

    head = facts.get("head_sha") or ""
    result.append(_lever("trust", "Pin this commit", ["trust", "init", "--to", head, "--confirm", head], [
        lock_condition,
        _condition("idle", "The build isn't running", state.status != "running", status_words(state)),
        _condition("commit", "Repository has a commit to pin", bool(head), head[:12]),
    ], confirm={"kind": "sha", "value": head, "length": 12,
                "prompt": "Type the first 12 characters of the commit you reviewed"},
        summary="Pin build.yaml, the phase prompts and the other pinned files at HEAD, plus this buildctl and both agent programs."))
    result.append(_lever("isolation", "Check the sandbox", ["isolation", "verify"], [trust_condition, lock_condition],
                         summary="Test the sandbox on this machine and save the result. Spends nothing."))
    result.append(_lever("auth", "Check agent logins", ["auth", "check"], [],
                         summary="Confirm codex and claude are logged in. Spends nothing."))
    result.append(_lever("bootstrap", "Create the build", ["bootstrap"], [
        trust_condition, isolation_condition, lock_condition,
        _condition("absent", "The build doesn't exist yet", not bootstrapped, "it already exists" if bootstrapped else "")],
        summary="Create the build's state so phases can run."))
    return result
