"""Internal values as the operator reads them, for the terminal UI.

The web console carries the same tables in app.js; keep the two in step. The values themselves
(statuses, operation kinds, event names) never change: only how they read on screen.
"""
from __future__ import annotations

import re

STEP_WORDS = {"pending": "not started", "clone_completed": "mid-phase", "committed": "committed, not merged"}
OP_STATUS_WORDS = {"started": "running", "completed": "finished", "failed": "failed",
                   "unknown": "may or may not have finished", "pending": "not started"}
FINDING_STATUS_WORDS = {"open": "open", "still_open": "still open", "unverified": "reviewer couldn't tell", "resolved": "fixed",
                        "superseded": "replaced", "operator_accepted": "you accepted it"}
TREATMENT_WORDS = {"fix": "fix now", "debt": "fix later", "debate": "debate", "human": "needs you",
                   "accept_risk": "reviewer suggests accepting the risk"}
VERDICT_WORDS = {"PASS": "passed it", "REMEDIATE": "asked for fixes", "DEBATE": "wants a debate",
                 "HUMAN_ESCALATION": "wants you to decide"}
CONFIG_SOURCE_WORDS = {"trusted snapshot": "pinned copy", "working tree (untrusted)": "working tree, not pinned yet"}
EVENT_WORDS = {
    "agent_record_closed": "agent record closed", "checkpoint_approved": "checkpoint approved",
    "checkpoint_reissued": "checkpoint set again", "clone_completed": "workspace ready", "debate_decided": "debate decided",
    "debate_outcome": "debate ended", "documentation_gates_failed": "docs checks failed",
    "documentation_remediation": "docs sent back", "documentation_scope_violation": "docs writer changed other files",
    "evidence_pruned": "old records removed", "evidence_sealed": "records sealed", "extra_attempt_consumed": "extra try used",
    "findings_deferred": "findings put off", "findings_restored": "findings brought back", "human_escalation": "stopped",
    "interactive_debate_consumed": "debate result used", "operation_completed": "agent call finished",
    "operation_failed": "agent call failed", "operation_reconciled": "unfinished call settled",
    "operation_started": "agent call started", "paused": "paused", "phase_committed": "phase committed",
    "phase_completed": "phase cleared", "phase_failed": "phase failed", "phase_rejected": "phase rejected",
    "phase_reopened": "phase reopened", "phase_result_refused": "implementer result refused", "phase_started": "phase started",
    "request_accepted": "request accepted", "request_terminal": "request finished", "resumed": "resumed",
    "retry_authorized": "retry allowed", "review_format_rejected": "review rejected as malformed",
    "review_reduced": "review decided", "stale_run_recovered": "dead run recovered", "state_saved": "state saved",
}


def step_words(step: str | None) -> str:
    return STEP_WORDS.get(step or "", (step or "").replace("_", " "))


def event_words(event_type: str) -> str:
    return EVENT_WORDS.get(event_type, event_type.replace("_", " "))


def config_source(source: str | None) -> str:
    return CONFIG_SOURCE_WORDS.get(source or "", source or "unreadable")


def op_words(kind: str | None) -> str:
    """An operation kind (`remediate-3`, `debate-1-turn-4`) as a phrase."""
    k = kind or ""
    if k == "implement":
        return "implementing"
    if match := re.fullmatch(r"remediate-(\d+)", k):
        return f"fix round {match[1]}"
    if match := re.fullmatch(r"review-(\d+)", k):
        return f"review {match[1]}"
    if match := re.fullmatch(r"document-(\d+)-(\d+)", k):
        return f"docs pass {int(match[2]) + 1}"
    if match := re.fullmatch(r"debate-(\d+)-turn-(\d+)", k):
        return f"debate {match[1]}, turn {match[2]}"
    if k.startswith(("gate", "doc-gate")):
        return "tests"
    return re.sub(r"[-_]", " ", k)


# Shared by the terminal and web activity feeds.
ACTIVITY_WORDS = {
    "kind_words": {
        "launched": "launched", "exited": "exited", "ran": "ran", "edit": "edited", "read": "read",
        "search": "searched", "tool": "tool", "message": "said", "reasoning": "thought",
    },
    "source_words": {"observed": "buildctl saw", "agent_reported": "agent says"},
    "flag_words": {
        "changed_unreported": "Changed, and the agent never mentioned it",
        "changed_possibly_by_command": "Changed with no file report. A command it ran may have written it",
        "reported_no_net_change": "The agent reported writing this, but it did not change",
        "reviewer_tool_outside_allowlist": "The reviewer used a tool outside its allowed list",
        "events_unparsed": "Some of the agent's events could not be read, so this comparison is weaker",
    },
    "title": "What agents did",
    "columns": ["Time", "Agent", "Did", "What", "Exit", "Source"],
    "off": ("Recording is off for this build, so there is no feed and no receipts. To turn it on, set "
            "evidence.recording in build.yaml, commit, and pin the new commit."),
    "empty": "Nothing recorded for this phase. Its records may have been cleaned up, or no agent has started.",
    "truncated": "Showing the most recent rows.",
    "record": "Full record for this row",
}


# Supervisor liveness words for both console surfaces.
HEARTBEAT_WORDS = {
    "working": "in progress",
    "quiet": "no output for {minutes}m",
    "stopped_responding": "buildctl stopped responding",
    "stopped_at": "buildctl stopped responding at {time}",
    "status_hint": "Run buildctl status to check the build.",
}


# Shared by the terminal and web phase detail.
PHASE_DETAIL_WORDS = {
    "findings": "Findings",
    "no_findings": "No open findings.",
    "calls": "Agent calls",
    "no_calls": "No agent calls yet.",
    "files": "Files",
    "file": "File",
    "bytes": "Bytes",
    "no_files": "The agents haven't written any files for this phase.",
    "docs": "Docs",
    "no_docs": "The docs writer hasn't reported yet.",
    "doc_change_kinds": {"added": "added", "updated": "updated", "removed": "removed", "fixed_stale": "fixed stale"},
}
