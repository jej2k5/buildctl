"""The terminal UI. Same read model, same levers, same ceremony as the web console.

Signals keep their shapes so they survive a 16-colour terminal: ■ stopped, ◆ waiting for you,
● clear, ◌ may not have finished, ▬ in progress, · not started.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any, TypeVar

from rich.markup import escape
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult, ScreenStackError
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.timer import Timer
from textual.widget import Widget
from textual.widgets import (Button, DataTable, Footer, Input, Label, RadioButton, RadioSet, Static, TabbedContent,
                             TabPane, TextArea)

from buildctl.supervisor.review import NON_BLOCKING_FINDING_STATUSES, SEVERITY

from .actions import Build, Refused
from .cli import checkout_warning
from .lessons_tui import LessonsPane
from .specialists_view import finding_author, grant_amount
from .words import (ACTIVITY_WORDS, FINDING_STATUS_WORDS, HEARTBEAT_WORDS, OP_STATUS_WORDS, PHASE_DETAIL_WORDS, TREATMENT_WORDS,
                    VERDICT_WORDS,
                    config_source, event_words, op_words, step_words)

# One colour per aspect, from the web console's dark palette (the README banner's hues). Shapes still
# carry the state on terminals that cannot show these colours.
DANGER, CAUTION, CLEAR, OCCUPIED, MUTED, INK = "#ff5a5f", "#f5a524", "#2fd58a", "#3b82f6", "#8e9bb8", "#e8eefc"
STAMP, BRAND_CYAN, BRAND_MID, BRAND_PURPLE = "#a259ff", "#22b8f0", "#6f8df8", "#a259ff"
# The banner's mark and wordmark: ">_" and "build" in ink, "ctl" stepping from cyan to purple.
BRAND = (f"[b {BRAND_CYAN}]>[/][b {BRAND_PURPLE}]_[/] [b {INK}]build[/]"
         f"[b {BRAND_CYAN}]c[/][b {BRAND_MID}]t[/][b {BRAND_PURPLE}]l[/]")
GLYPH = {"danger": ("■", DANGER), "caution": ("◆", CAUTION), "clear": ("●", CLEAR),
         "unknown": ("◌", MUTED), "occupied": ("▬", OCCUPIED), "pending": ("·", MUTED)}
THEME = Theme(name="interlocking", primary="#3a4a6b", secondary="#22304d", accent="#a9b6d3", foreground=INK,
              background="#0a1020", surface="#0e1629", panel="#141d33", warning=CAUTION, error=DANGER,
              success=CLEAR, dark=True)
WORDS = {"danger": "stopped", "caution": "waiting for you", "clear": "clear", "unknown": "may not have finished",
         "occupied": "in progress", "pending": "not started"}
PRIMARY = ("start", "recover", "pause", "resume", "approve", "grant", "retry", "reconcile-accept", "reconcile-retry")
STOP_LEVERS = ("approve", "decide", "grant", "retry", "reconcile-accept", "reconcile-retry", "recover")
# The same three rulings, in the same words, as the web console's Decide form.
ANSWERS = (("finding-stands", "The finding stands", "The builder makes the changes the findings require."),
           ("code-stands", "The code stands", "The findings close. The phase is reviewed once more, then commits."),
           ("own", "My own ruling", "The builder implements what you write below."))
SETUP_LEVERS = ("trust", "isolation", "auth", "bootstrap")
ACTIVITY_WIDTHS = (8, 11, 8, 19, 4, 12)


WidgetType = TypeVar("WidgetType", bound=Widget)


def find_widget(owner: App | Widget, selector: str, widget_type: type[WidgetType]) -> WidgetType | None:
    if not owner.is_running or (isinstance(owner, Widget) and not owner.is_attached):
        return None
    try:
        widget = owner.query_one(selector, widget_type)
    except (NoMatches, ScreenStackError):
        return None
    return widget if widget.is_attached else None


def glyph(aspect: str) -> str:
    char, colour = GLYPH.get(aspect, ("?", "white"))
    return f"[{colour}]{char}[/]"


DOC_MODE_WORDS = {"required": "docs required", "optional": "docs optional", "off": "docs off for this phase"}


SPINNER = "|/-\\"
SPINNER_INTERVALS = {"working": 0.125, "quiet": 0.5}


def heartbeat_status(heartbeat: dict[str, Any], now: datetime) -> str:
    status = heartbeat.get("status", "absent")
    if status in SPINNER_INTERVALS and now - datetime.fromisoformat(heartbeat["at"]) >= timedelta(seconds=15):
        return "stopped_responding"
    return status


def stopped_message(heartbeat: dict[str, Any]) -> str:
    if at := heartbeat.get("at"):
        return HEARTBEAT_WORDS["stopped_at"].format(time=datetime.fromisoformat(at).astimezone().strftime("%H:%M"))
    return HEARTBEAT_WORDS["stopped_responding"]


def elapsed(start: datetime, end: datetime) -> str:
    hours, remainder = divmod(max(0, int((end - start).total_seconds())), 3600)
    minutes, seconds = divmod(remainder, 60)
    return (f"{hours}h " if hours else "") + f"{minutes}m {seconds:02d}s"


def steps_text(p: dict[str, Any] | None, model: dict[str, Any] | None = None,
               now: datetime | None = None, frame: str | None = None) -> str:
    """The phase's step track, one step per row, with the same glyphs as the web console."""
    track = (p or {}).get("track") or {}
    steps = track.get("steps") or []
    model = model or {}
    heartbeat = model.get("heartbeat") or {}
    now = now or datetime.now(timezone.utc)
    status = heartbeat_status(heartbeat, now)
    stopped = status == "stopped_responding"
    rows = [f"{stopped_message(heartbeat)}. {HEARTBEAT_WORDS['status_hint']}"] if stopped else []
    h = heartbeat if p and heartbeat.get("phase") == p["number"] else {}
    if not steps or (not h and not any(st["aspect"] != "pending" or st.get("skipped") for st in steps)):
        return "\n".join(rows)
    live = status in SPINNER_INTERVALS
    head = [f"attempt {track.get('attempt') or 1}", DOC_MODE_WORDS.get(track.get("documentation") or "", "")]
    title = f"Phase {p['number']}"
    current = None
    end = datetime.fromisoformat(h["at"]) if stopped and h.get("at") else now
    if h:
        current = next((i for i, st in enumerate(steps) if st["name"] == h.get("track_step") and not st.get("skipped")),
                       next((i for i, st in enumerate(steps) if st["aspect"] == "occupied"), None))
        position = next(i for i, phase in enumerate(model["phases"], 1) if phase["number"] == p["number"])
        title = f"Phase {position} of {len(model['phases'])}"
        if current is not None:
            title += f" · step {current + 1} of {len(steps)} ({steps[current]['name']})"
        phase = model.get("current") or {}
        limit = (model["config"].get("limits") or {}).get("max_phase_minutes")
        if phase.get("number") == p["number"] and phase.get("deadline_at") and limit:
            # The recorded deadline is set when the phase attempt starts.
            start = datetime.fromisoformat(phase["deadline_at"]) - timedelta(minutes=limit)
            head.append(f"Phase elapsed {elapsed(start, end)}")
    rows.insert(0, f"[b]{escape(title)}[/b]  [dim]{escape(' · '.join(filter(None, head)))}[/dim]")
    for i, st in enumerate(steps):
        active = i == current
        aspect = st["aspect"]
        if active and live:
            aspect = "occupied"
        elif (active and stopped) or (h and aspect == "occupied"):
            aspect = "unknown"
        marker = f"[{OCCUPIED}]{escape(frame)}[/]" if active and live and frame else glyph(aspect)
        details = [st.get("meta") or ""]
        if active:
            if start := h.get("step_started_at"):
                details.append(f"Step elapsed {elapsed(datetime.fromisoformat(start), end)}")
            if status == "quiet":
                minutes = int((now - datetime.fromisoformat(h["last_activity_at"])).total_seconds() // 60)
                details.append(HEARTBEAT_WORDS["quiet"].format(minutes=minutes))
            elif live:
                details.append(HEARTBEAT_WORDS["working"])
        meta = escape(" · ".join(filter(None, details)))
        meta = f"[{DANGER}]{meta}[/]" if aspect == "danger" else f"[dim]{meta}[/dim]"
        rows.append(f"  {marker} {st['name']:<10} {meta}")
    return "\n".join(rows)


class ProgressTrack(Static):
    def __init__(self, phase: dict[str, Any] | None, model: dict[str, Any]):
        super().__init__(classes="steps", id="progress-steps")
        self.phase = phase
        self.model = model
        self.spinner_timer: Timer | None = None
        self.frame = 0

    def on_mount(self) -> None:
        heartbeat = self.model.get("heartbeat") or {}
        status = heartbeat_status(heartbeat, datetime.now(timezone.utc))
        if (self.app.animation_level != "none" and status in SPINNER_INTERVALS
                and self.phase and heartbeat.get("phase") == self.phase["number"]):
            self.spinner_timer = self.set_interval(SPINNER_INTERVALS[status], self.advance)
        if status in SPINNER_INTERVALS and self.spinner_timer is None:
            self.set_interval(1, self.refresh_progress)
        self.refresh_progress()

    def advance(self) -> None:
        self.frame = (self.frame + 1) % len(SPINNER)
        self.refresh_progress()

    def refresh_progress(self) -> None:
        if not self.is_attached or not self.app.is_running:
            return
        now = datetime.now(timezone.utc)
        heartbeat = self.model.get("heartbeat") or {}
        if self.spinner_timer and heartbeat_status(heartbeat, now) == "stopped_responding":
            self.spinner_timer.stop()
            self.spinner_timer = None
        frame = SPINNER[self.frame] if self.spinner_timer else None
        track = steps_text(self.phase, self.model, now, frame)
        self.update(track)
        self.display = bool(track)


def ago(iso: str | None) -> str:
    if not iso:
        return "never"
    seconds = max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds())
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h {int(seconds % 3600 // 60)}m ago"
    return f"{int(seconds // 86400)}d ago"


def build_aspect(m: dict[str, Any]) -> tuple[str, str, str]:
    st = m["state"]
    if m["state_error"] or not m["audit"]["ok"]:
        return "danger", "State unreadable", m["state_error"] or m["audit"]["error"] or ""
    if not m["bootstrapped"]:
        return "pending", "Not set up", "finish setup to create the build"
    where = f"phase {st['current_phase']}" if st.get("current_phase") is not None else ""
    heartbeat = m.get("heartbeat") or {}
    if heartbeat_status(heartbeat, datetime.now(timezone.utc)) == "stopped_responding":
        return "unknown", stopped_message(heartbeat), HEARTBEAT_WORDS["status_hint"]
    if st["status"] == "running" and m["lock"]["held"]:
        return "occupied", "Running", f"phase {st['current_phase']} · {step_words(st['phase_step'])}"
    if st["status"] == "running":
        return "unknown", "Run died", "no buildctl process is running it"
    if any(lever["action"] == "reconcile-retry" for lever in m["levers"]):
        return "unknown", "Unfinished agent call", where
    if st["pending_approval"] or (m["escalation"] or {}).get("aspect") == "caution":
        return "caution", "Waiting for you", where
    if st["status"] in ("human_escalation", "failed"):
        return "danger", "Stopped", where
    if st["status"] == "paused":
        return "caution", "Paused", "no new work starts"
    if st["status"] == "complete":
        return "clear", "Complete", f"{len(st['completed_phases'])} phases"
    return "clear", "Ready", f"{len(m['phases']) - len(st['completed_phases'])} phases to run"


def lever_key(lever: dict[str, Any]) -> str:
    argv = lever["argv"]
    return f"{lever['action']}:{argv[argv.index('--operation') + 1]}" if "--operation" in argv else lever["action"]


def lever_operation(lever: dict[str, Any]) -> str | None:
    argv = lever["argv"]
    return argv[argv.index("--operation") + 1] if "--operation" in argv else None


class Confirm(ModalScreen[str | None]):
    """Typed confirmation against the evidence. The nonce is sent by the console, never typed."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, lever: dict[str, Any]):
        super().__init__()
        self.lever = lever
        confirm = lever["confirm"]
        self.cost_grant = confirm.get("kind") == "phase_cost"
        value = str(confirm["value"])
        self.want = value[:confirm["length"]] if confirm["length"] else value

    def compose(self) -> ComposeResult:
        confirm = self.lever["confirm"]
        value = str(confirm["value"])
        with Vertical(id="ceremony"):
            yield Label(f"[b]{escape(self.lever['label'])}[/b]")
            yield Static(escape(self.lever["summary"]), classes="muted")
            evidence = f"Phase {value}" if self.cost_grant else f"[b u #a259ff]{escape(self.want)}[/]{escape(value[len(self.want):])}"
            yield Static(evidence, id="evidence")
            yield Label(escape(confirm["prompt"]))
            yield Input(placeholder="Dollars" if self.cost_grant else self.want[:3] + "…", id="typed")
            yield Static("If anything changes before you confirm, buildctl refuses it.", id="hint",
                         classes="muted")
            with Horizontal(classes="buttons"):
                yield Button("Approve" if self.cost_grant else "Confirm", id="sign", variant="primary", disabled=True)
                yield Button("Cancel", id="cancel")

    @on(Input.Changed, "#typed")
    def typed(self, event: Input.Changed) -> None:
        button = find_widget(self, "#sign", Button)
        hint = find_widget(self, "#hint", Static)
        if button is None or hint is None:
            return
        match = grant_amount(event.value) is not None if self.cost_grant else event.value.strip().lower() == self.want.lower()
        button.disabled = not match
        hint.update(
            "Matches. Confirming writes it to the history log." if match
            else ("Enter a dollar amount greater than zero." if self.cost_grant else "Doesn't match yet.") if event.value else "")

    @on(Input.Submitted, "#typed")
    def submitted(self) -> None:
        button = find_widget(self, "#sign", Button)
        if button is not None and not button.disabled:
            self.sign()

    @on(Button.Pressed, "#sign")
    def sign(self) -> None:
        typed = find_widget(self, "#typed", Input)
        if typed is not None:
            self.dismiss(typed.value)

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)


class Decide(ModalScreen[tuple[str, str] | None]):
    """Rule on a debate: one of three answers, and text (required for your own ruling)."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, lever: dict[str, Any]):
        super().__init__()
        self.lever = lever

    def compose(self) -> ComposeResult:
        with Vertical(id="ceremony"):
            yield Label("[b]Decide the debate[/b]")
            yield Static(escape(self.lever["summary"]), classes="muted")
            with RadioSet(id="answer"):
                for key, label, hint in ANSWERS:
                    yield RadioButton(f"{label}  [dim]{escape(hint)}[/dim]", name=key)
            yield Label("A note for the record (optional)", id="text-label")
            yield TextArea(id="text")
            yield Static("It's saved as a decision record marked \"Decided by: operator\". "
                         "If the build moves on before you confirm, buildctl refuses it.", id="hint", classes="muted")
            with Horizontal(classes="buttons"):
                yield Button("Record my decision", id="sign", variant="primary", disabled=True)
                yield Button("Cancel", id="cancel")

    def answer(self) -> str | None:
        answers = find_widget(self, "#answer", RadioSet)
        pressed = answers.pressed_button if answers is not None else None
        return pressed.name if pressed else None

    def ready(self) -> bool:
        answer = self.answer()
        text = find_widget(self, "#text", TextArea)
        return text is not None and answer is not None and (answer != "own" or bool(text.text.strip()))

    @on(RadioSet.Changed)
    @on(TextArea.Changed)
    def changed(self) -> None:
        label = find_widget(self, "#text-label", Label)
        button = find_widget(self, "#sign", Button)
        if label is None or button is None:
            return
        own = self.answer() == "own"
        label.update("Your ruling (required)" if own else "A note for the record (optional)")
        button.disabled = not self.ready()

    @on(Button.Pressed, "#sign")
    def sign(self) -> None:
        text = find_widget(self, "#text", TextArea)
        if text is not None and self.ready():
            self.dismiss((self.answer() or "", text.text.strip()))

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)


class Lever(Vertical):
    """One action and the conditions that unlock it."""

    def __init__(self, lever: dict[str, Any], index: int):
        super().__init__(classes="lever" + ("" if lever["enabled"] else " locked"))
        self.lever, self.index = lever, index

    def compose(self) -> ComposeResult:
        lever = self.lever
        tags = (" [reverse] paid [/]" if lever["spends"] else "") + (" [reverse] keeps running in the background [/]" if lever["detached"] else "")
        with Horizontal(classes="lever-head"):
            yield Static(f"[b]{lever['number']:02d}[/b]", classes="plate")
            yield Static(f"[b]{escape(lever['label'])}[/b]{tags}\n[dim]{escape(lever['summary'])}[/dim]", classes="lever-title")
            yield Button(lever["label"] if not lever["confirm"] else lever["label"] + "…",
                         id=f"lever-{self.index}", disabled=not lever["enabled"],
                         variant="primary" if lever["enabled"] and not lever["confirm"] else "default")
        lines = []
        for condition in lever["conditions"]:
            aspect = "clear" if condition["held"] is True else "danger" if condition["held"] is False else "unknown"
            label = escape(condition["label"])
            if condition["held"] is False:
                label = f"[{DANGER}]{label}[/]"
            detail = f"  [dim]{escape(condition['detail'])}[/dim]" if condition["detail"] else ""
            lines.append(f"  {glyph(aspect)} {label}{detail}")
        blocked = [c["label"][:1].lower() + c["label"][1:] for c in lever["conditions"] if c["held"] is False]
        if blocked:
            lines.append(f"  [dim]Not available until: {escape('; '.join(blocked))}.[/dim]")
        if lines:
            yield Static("\n".join(lines), classes="conds")


class ReadOnlyPane(ModalScreen[None]):
    BINDINGS = [Binding("escape", "close_record", "Back", priority=True)]

    def __init__(self, title: str, text: str):
        super().__init__()
        self.heading = title
        self.text = text

    def compose(self) -> ComposeResult:
        with Vertical(id="record-pane"):
            yield Label(self.heading, classes="h2", markup=False)
            with VerticalScroll():
                yield Static(self.text, id="record-text", markup=False)
        yield Footer()

    def action_close_record(self) -> None:
        self.dismiss()


class ActivityRecord(ReadOnlyPane):
    def __init__(self, text: str):
        super().__init__(ACTIVITY_WORDS["record"], text)


def cost_cells(group: dict[str, Any] | None) -> tuple[str, str]:
    if group is None:
        return "unavailable", "unavailable"
    flat = group.get("flat_usd")
    flat_text = f"${flat:.2f}" if flat is not None else "not reported"
    if not group["calls"]:
        flat_text = "$0.00"
    reported = group.get("reported_usd")
    if reported is None:
        return flat_text, "not reported"
    partial = " (partial)" if group["missing_reported_dollars"] else ""
    return flat_text, f"${reported:.2f}{partial}"


def cost_line(group: dict[str, Any] | None) -> str:
    flat, reported = cost_cells(group)
    return f"Flat {flat} · Reported {reported}"


def cost_totals(report: dict[str, Any] | None) -> str:
    if report is None:
        return "Cost totals unavailable"
    total = cost_line(report["total"])
    if report["today"] is not None:
        total += "\nToday (UTC) · " + cost_line(report["today"])
    return total


def cost_notices(report: dict[str, Any] | None) -> list[str]:
    return [f"{glyph('caution')} {escape(notice)}" for notice in (report or {}).get("notices", [])]


def spending_text(phase: dict[str, Any] | None) -> str:
    spending = (phase or {}).get("spending", {})
    labels = {"total": "Phase budget used", "limit": "Limit", "left": "Left", "granted": "Approved extra"}
    return " · ".join(f"{labels[key]} {value}" for key, value in spending.items())


class BuildctlTUI(App[None]):
    TITLE = "buildctl"
    CSS = """
    Screen { background: $surface; }
    #bar { height: 3; padding: 0 1; background: #060a16; color: #e8eefc; }
    #brand { width: auto; padding: 0 3 0 0; content-align: left middle; }
    #aspect { width: 1fr; content-align: left middle; }
    #facts { width: auto; content-align: right middle; color: #a9b6d3; }
    .muted { color: $text-muted; }
    .lever { border: solid $panel-lighten-2; padding: 0 1; margin: 0 0 1 0; height: auto; }
    .lever.locked { border: solid $panel; }
    .lever-head { height: auto; }
    .plate { width: 5; border: solid $foreground-muted; height: 3; content-align: center middle; }
    .lever.locked .plate { color: $text-muted; }
    .lever-title { width: 1fr; padding: 0 1; height: auto; }
    .lever-head Button { min-width: 18; }
    .conds { padding: 0 0 0 6; height: auto; }
    #checkout-warning { height: auto; padding: 0 1; color: #f5a524; }
    #stop { padding: 1 2; height: auto; margin: 0 0 1 0; }
    #stop.danger { border: heavy #ff5a5f; }
    #stop.caution { border: heavy #f5a524; }
    #stop.unknown { border: dashed #8e9bb8; }
    #line { height: auto; padding: 1 1; border: solid $panel-lighten-1; margin: 0 0 1 0; }
    .h2 { text-style: bold; margin: 1 0 0 0; height: auto; }
    #phase-detail, #phase-findings, #phase-calls, #phase-files-empty, #phase-docs { height: auto; padding: 0 1; }
    #activity-table, #phase-files { max-height: 12; }
    ReadOnlyPane { align: center middle; }
    #record-pane { width: 95%; height: 85%; border: solid $primary; padding: 0 1; background: $surface; }
    DataTable { height: auto; max-height: 30; }
    #ceremony { width: 72; height: auto; padding: 1 2; border: thick #a259ff; background: $surface; }
    Confirm { align: center middle; }
    #evidence { margin: 1 0; }
    .buttons { height: auto; margin-top: 1; }
    .buttons Button { margin-right: 2; }
    #result { height: auto; padding: 0 1; }
    """
    BINDINGS = [
        Binding("1", "tab('plan')", "Plan"), Binding("2", "tab('line')", "Progress"), Binding("3", "tab('stop')", "Stop"),
        Binding("4", "tab('phases')", "Phases"), Binding("5", "tab('ledger')", "History"), Binding("6", "tab('setup')", "Setup"),
        Binding("7", "tab('lessons')", "Lessons"),
        Binding("r", "refresh", "Refresh"), Binding("q", "quit", "Quit"),
    ]

    def __init__(self, build: Build):
        super().__init__()
        self.build = build
        self.model: dict[str, Any] | None = None
        self.fingerprint = ""
        self.result = ""
        self.levers_by_number: dict[int, dict[str, Any]] = {}
        self.activity_phase: int | None = None
        self.activity_rows: list[dict[str, Any]] = []
        self.phase_files: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        with Horizontal(id="bar"):
            yield Static(BRAND, id="brand")
            yield Static("", id="aspect")
            yield Static("", id="facts")
        warning = checkout_warning(self.build.repo)
        if warning:
            yield Static(warning, id="checkout-warning", markup=False)
        with TabbedContent(initial="plan-tab"):
            with TabPane("Plan", id="plan-tab"):
                yield VerticalScroll(id="plan-view")
            with TabPane("Progress", id="line-tab"):
                yield VerticalScroll(id="line-view")
            with TabPane("Stop", id="stop-tab"):
                yield VerticalScroll(id="stop-view")
            with TabPane("Phases", id="phases-tab"):
                with VerticalScroll():
                    yield Static("", id="phase-cost-totals")
                    yield DataTable(id="phases", cursor_type="row", zebra_stripes=False)
                    yield Static("", id="phase-detail")
                    yield Static(ACTIVITY_WORDS["title"], classes="h2")
                    yield Static("", id="activity-flags", markup=False)
                    yield Static("", id="activity-status", markup=False)
                    yield DataTable(id="activity-table", cursor_type="row", zebra_stripes=True)
                    yield Static(PHASE_DETAIL_WORDS["findings"], classes="h2")
                    yield Static("", id="phase-findings", markup=False)
                    yield Static(PHASE_DETAIL_WORDS["calls"], classes="h2")
                    yield Static("", id="phase-calls")
                    yield Static(PHASE_DETAIL_WORDS["files"], classes="h2")
                    yield Static("", id="phase-files-empty", markup=False)
                    yield DataTable(id="phase-files", cursor_type="row", zebra_stripes=True)
                    yield Static(PHASE_DETAIL_WORDS["docs"], id="phase-docs-heading", classes="h2")
                    yield Static("", id="phase-docs", markup=False)
            with TabPane("History", id="ledger-tab"):
                with VerticalScroll():
                    yield Static("", id="chain")
                    yield DataTable(id="ledger", cursor_type="row")
            with TabPane("Setup", id="setup-tab"):
                yield VerticalScroll(id="setup-view")
            with TabPane("Lessons", id="lessons-tab"):
                yield LessonsPane(self.build)
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = "interlocking"
        phases = find_widget(self, "#phases", DataTable)
        activity = find_widget(self, "#activity-table", DataTable)
        files = find_widget(self, "#phase-files", DataTable)
        heading = find_widget(self, "#phase-docs-heading", Static)
        docs = find_widget(self, "#phase-docs", Static)
        ledger = find_widget(self, "#ledger", DataTable)
        if (phases is None or activity is None or files is None
                or heading is None or docs is None or ledger is None):
            return
        phases.add_columns("#", " ", "Phase", "Attempts", "Reviews", "Fixes", "Debates", "Flat", "Reported", "Merge")
        for label, width in zip(ACTIVITY_WORDS["columns"], ACTIVITY_WIDTHS):
            activity.add_column(label, width=width)
        activity.display = False
        files.add_column(PHASE_DETAIL_WORDS["file"], width=57)
        files.add_column(PHASE_DETAIL_WORDS["bytes"], width=13)
        files.display = False
        heading.display = False
        docs.display = False
        ledger.add_columns("#", "Time", "Event", "Phase", "Detail")
        self.action_refresh()
        self.set_interval(2.0, self.action_refresh)

    def action_tab(self, name: str) -> None:
        tabs = find_widget(self, "TabbedContent", TabbedContent)
        if tabs is not None:
            tabs.active = f"{name}-tab"

    @work(exclusive=True, group="read")
    async def action_refresh(self) -> None:
        model = await asyncio.to_thread(self.build.model)
        if self.is_running:
            self.call_later(self.apply_refresh, model)

    @on(TabbedContent.TabActivated)
    def activate_lessons(self, event: TabbedContent.TabActivated) -> None:
        if event.pane.id == "lessons-tab":
            event.pane.query_one(LessonsPane).refresh_lessons()

    async def apply_refresh(self, model: dict[str, Any]) -> None:
        if not self.is_running:
            return
        fingerprint = json.dumps({**model, "generated_at": None,
                                  "isolation": {**model["isolation"], "age_hours": None}}, sort_keys=True, default=str)
        if fingerprint != self.fingerprint:
            self.fingerprint = fingerprint
            await self.render_model(model)
        else:
            self.refresh_phase_detail()

    @on(TabbedContent.TabActivated)
    def refresh_phase_detail(self) -> None:
        tabs = find_widget(self, "TabbedContent", TabbedContent)
        if tabs is None or tabs.active != "phases-tab":
            return
        table = find_widget(self, "#phases", DataTable)
        if table is not None:
            self.show_phase(table.cursor_row)

    async def render_model(self, m: dict[str, Any]) -> None:
        aspect_view = find_widget(self, "#aspect", Static)
        facts = find_widget(self, "#facts", Static)
        if aspect_view is None or facts is None:
            return
        first = self.model is None
        self.model = m
        aspect, word, sub = build_aspect(m)
        aspect_view.update(f"{glyph(aspect)} [b]{escape(word)}[/b]  [dim]{escape(sub or '')}[/dim]")
        iso = m["isolation"]
        facts.update(
            ("[b]╌DEMO╌[/]  " if m.get("demo") else "") +
            f"Budget ${m['budget']['spent_today']:.2f} of ${m['budget']['limit']:.2f} today   "
            f"{glyph('clear' if iso['fresh'] else 'caution')} sandbox {ago(iso['verified_at'])}   "
            f"{glyph('clear' if m['trust']['ok'] else 'danger')} pinned {escape((m['trust'].get('governance_sha') or 'none')[:8])}   "
            f"lock {'pid ' + str(m['lock']['pid']) if m['lock']['held'] else 'free'}")
        self.sub_title = m['repo']['path']
        self.levers_by_number = {index: lever for index, lever in enumerate(m["levers"])}
        await self.render_line(m)
        await self.render_stop(m)
        self.render_phases(m)
        self.render_ledger(m)
        await self.render_setup(m)
        await self.render_plan(m)
        if first and not m["bootstrapped"]:
            self.action_tab("setup")
        elif first and m["escalation"]:
            self.action_tab("stop")

    def lever_widgets(self, m: dict[str, Any], actions: tuple[str, ...], *, enabled_first: bool = True,
                      always: tuple[str, ...] = ()) -> list[Lever]:
        chosen = [(i, lever) for i, lever in enumerate(m["levers"]) if lever["action"] in actions
                  and (lever["enabled"] or lever["action"] in always or actions != PRIMARY)]
        if enabled_first:
            chosen.sort(key=lambda item: not item[1]["enabled"])
        return [Lever(lever, index) for index, lever in chosen]

    def line_text(self, m: dict[str, Any]) -> Text:
        track, numbers, signals = Text(), Text(), Text()
        phases = m["phases"]
        cleared = 0
        while cleared < len(phases) and phases[cleared]["aspect"] == "clear":
            cleared += 1
        # The cleared stretch from phase 0 is one counted segment, as on the web line.
        if cleared >= 3:
            label = f" {phases[0]['number']}–{phases[cleared - 1]['number']} clear "
            track.append("━━" + label + "━━", style=INK)
            signals.append(" " * (len(label) + 4))
            numbers.append(" " * (len(label) + 4))
            phases = phases[cleared:]
        offset = len(track.plain)
        for phase in phases:
            aspect = phase["aspect"]
            char, colour = {"clear": ("━━", INK), "pending": ("╌╌", MUTED)}.get(aspect, ("██", GLYPH[aspect][1]))
            if phase["milestones"]:
                char = char[0] + "▣"
            track.append(char, style=colour)
            if phase["checkpoint"]:
                current = phase["number"] == m["state"]["current_phase"]
                signal = ("caution" if current and m["state"]["pending_approval"] else
                          "clear" if aspect == "clear" or current else "danger")
                signals.append(GLYPH[signal][0], style=GLYPH[signal][1]).append(" ")
            else:
                signals.append("  ")
            label = str(phase["number"])
            numbers.append(label.ljust(2) if phase["number"] % 5 == 0 or aspect not in ("clear", "pending") else "  ",
                           style="bold" if aspect not in ("clear", "pending") else "dim")
        stations = Text()
        for position, phase in enumerate(phases):
            for name in phase["milestones"]:
                column = offset + position * 2 + 1
                label = f"▲ {name.upper()} · {phase['number']}"
                stations.append(" " * max(1, column - len(stations.plain)))
                stations.append(label, style="bold")
        result = Text()
        result.append_text(signals).append("\n").append_text(track).append("\n").append_text(numbers)
        if stations.plain:
            result.append("\n").append_text(stations)
        result.append(f"\n{len(m['state']['completed_phases'])} of {len(m['phases'])} phases clear · ▣ milestone",
                      style=MUTED)
        return result

    def release_check_line(self, m: dict[str, Any]) -> list[Static]:
        if check := m.get("release_check"):
            return [Static(f"{glyph(check['aspect'])} {escape(check['message'])}", classes=check["aspect"])]
        return []

    async def render_line(self, m: dict[str, Any]) -> None:
        view = find_widget(self, "#line-view", VerticalScroll)
        if view is None:
            return
        await view.remove_children()
        if not self.is_running or not view.is_attached:
            return
        widgets: list[Any] = []
        if m["escalation"]:
            widgets.append(self.stop_panel(m, compact=True))
        widgets.append(Static(self.line_text(m), id="line"))
        number = (m.get("heartbeat") or {}).get("phase")
        if number is None:
            number = m["state"]["current_phase"]
        current = next((p for p in m["phases"] if p["number"] == number), None)
        widgets.append(ProgressTrack(current, m))
        widgets.append(Static("Spend by phase", classes="h2"))
        report = m.get("cost_report")
        widgets.append(Static(cost_totals(report)))
        widgets.extend(Static(notice, classes="caution") for notice in cost_notices(report))
        if report:
            for phase, group in report["phases"].items():
                widgets.append(Static(f"Phase {phase} · {cost_line(group)}"))
        widgets.append(Static("What you can do  [dim]each action unlocks only when everything under it is true[/dim]", classes="h2"))
        widgets.extend(self.release_check_line(m))
        widgets.extend(self.lever_widgets(m, PRIMARY, always=("start", "recover")))
        if self.result:
            widgets.append(Static(self.result, id="result"))
        await view.mount(*widgets)

    def stop_panel(self, m: dict[str, Any], compact: bool) -> Static:
        e = m["escalation"]
        aspect, word, _ = build_aspect(m)
        number = m["state"]["current_phase"]
        phase = next((p for p in m["phases"] if p["number"] == number), None)
        where = f"   phase [b]{number}[/b] · {escape(phase['name'])} · attempt {phase['attempts']}" if phase else ""
        text = (f"{glyph(aspect)} [b]{escape(e['meaning'])}[/b]{where}\n"
                f"[b]What to do:[/b] {escape(e['remedy'])}\n[dim]code {escape(e['code'])}[/dim]")
        if not compact and e.get("detail"):
            text += f"\n\n[dim]{escape(e['detail'])}[/dim]"
        if e["code"] == "PHASE_COST_LIMIT" and (spending := spending_text(phase)):
            text += f"\n{cost_line((phase or {}).get('cost_summary'))}\n{escape(spending)}"
        if compact:
            text += "\n[dim]Press 3 for what happened and what you can do.[/dim]"
        return Static(text, id="stop", classes=aspect)

    async def render_stop(self, m: dict[str, Any]) -> None:
        view = find_widget(self, "#stop-view", VerticalScroll)
        if view is None:
            return
        await view.remove_children()
        if not self.is_running or not view.is_attached:
            return
        if not m["escalation"]:
            _, word, _ = build_aspect(m)
            await view.mount(Static(f"Nothing is stopped. The build is {word.lower()}.\n[dim]When buildctl stops, this tab "
                                    "says why, shows what happened, and offers only the actions buildctl will accept.[/dim]"))
            return
        widgets: list[Any] = [self.stop_panel(m, compact=False)]
        current = next((p for p in m["phases"] if p["number"] == m["state"]["current_phase"]), None)
        track = steps_text(current)
        if track:
            widgets.append(Static(track, classes="steps"))
        approval = m["state"]["pending_approval"]
        if approval:
            widgets.append(Static("What you are approving", classes="h2"))
            widgets.append(Static(f"  checkpoint   {escape(approval['checkpoint'])}\n  attempt      {approval['phase_attempt']}\n"
                                  f"  tree hash    {approval['tree_hash']}\n  pinned       {approval['governance_sha']}"))
        review = (m["current"] or {}).get("review")
        findings = [f for f in (review["findings"] if review else m["findings"]["open"])
                    if f.get("status") not in ("resolved", "superseded")]
        if findings:
            order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
            findings.sort(key=lambda f: order.get(f["severity"], 9))
            verdict = f" · the reviewer {VERDICT_WORDS.get(review['verdict'], review['verdict'])}" if review else ""
            widgets.append(Static(f"Findings  [dim]{len(findings)} open{verdict}[/dim]", classes="h2"))
            colour = {"CRITICAL": f"bold {DANGER}", "HIGH": DANGER, "MEDIUM": CAUTION, "LOW": MUTED}
            lines = []
            for f in findings:
                author = finding_author(f)
                lines.append(f"  [{colour.get(f['severity'], 'default')}]{f['severity']:<8}[/] [b]{escape(f['claim'])}[/b]\n"
                             f"           [dim]{escape(f['path'])}:{f.get('line', '')} · {escape(f['kind'])} · "
                             f"{escape(FINDING_STATUS_WORDS.get(f.get('status') or 'open', f.get('status') or 'open'))}"
                             f"{' · ' + escape(TREATMENT_WORDS.get(f['treatment'], f['treatment'])) if f.get('treatment') else ''}"
                             f"{' · ' + escape(author) if author else ''}[/dim]")
                if f.get("required_change"):
                    lines.append(f"           change: {escape(f['required_change'])}")
            widgets.append(Static("\n".join(lines)))
        debate = (m["current"] or {}).get("debate")
        if debate and debate.get("awaiting_decision"):
            lead = ("The review sent these findings to a debate." if debate.get("interactive")
                    else "The agents didn't agree on these findings.")
            lines = [f"  {escape(lead)} Decide under What you can do."]
            for f in debate.get("findings") or []:
                lines.append(f"  [b]{escape(str(f.get('severity') or ''))}[/b] {escape(str(f.get('path') or ''))}\n"
                             f"    {escape(str(f.get('claim') or ''))}")
                if f.get("rationale"):
                    lines.append(f"    [dim]why:[/dim] {escape(str(f['rationale']))}")
                if f.get("required_change"):
                    lines.append(f"    [dim]asks for:[/dim] {escape(str(f['required_change']))}")
            for turn in debate.get("turns") or []:
                lines.append(f"  [dim]turn {turn['turn']} · {escape(str(turn['side']))}[/dim]  {escape(str(turn['argument'])[:600])}")
            widgets.append(Static(f"Debate  [dim]{len(debate.get('findings') or [])} finding(s)[/dim]", classes="h2"))
            widgets.append(Static("\n".join(lines)))
        widgets.append(Static("What you can do  [dim]only what buildctl will accept right now[/dim]", classes="h2"))
        widgets.extend(self.release_check_line(m))
        levers = self.lever_widgets(m, STOP_LEVERS)
        widgets.extend(levers or [Static("Nothing to do here. Fix the cause outside buildctl, then come back.")])
        if self.result:
            widgets.append(Static(self.result, id="result"))
        await view.mount(*widgets)

    def render_phases(self, m: dict[str, Any]) -> None:
        table = find_widget(self, "#phases", DataTable)
        if table is None:
            return
        if totals := find_widget(self, "#phase-cost-totals", Static):
            report = m.get("cost_report")
            totals.update("\n".join([cost_totals(report), *cost_notices(report)]))
        cursor = table.cursor_row
        table.clear()
        for p in m["phases"]:
            table.add_row(str(p["number"]), Text.from_markup(glyph(p["aspect"])),
                          p["name"] + ("  [checkpoint]" if p["checkpoint"] else ""),
                          str(p["attempts"] or ""), str(p["reviews"] or ""), str(p["remediations"] or ""),
                          str(p["debates"] or ""), *cost_cells(p.get("cost_summary")), p["merge_policy"],
                          key=str(p["number"]))
        if cursor is not None and cursor < table.row_count:
            table.move_cursor(row=cursor)
        self.refresh_phase_detail()

    @on(DataTable.RowHighlighted, "#phases")
    def phase_highlighted(self, event: DataTable.RowHighlighted) -> None:
        tabs = find_widget(self, "TabbedContent", TabbedContent)
        if tabs is not None and tabs.active == "phases-tab":
            self.show_phase(event.data_table.cursor_row)

    def show_phase(self, row: int) -> None:
        detail = find_widget(self, "#phase-detail", Static)
        if detail is None:
            return
        phases = self.model["phases"] if self.model else []
        phase = phases[row] if 0 <= row < len(phases) else None
        lines = []
        if phase:
            aspect = phase["aspect"]
            lines.append(f"{glyph(aspect)} [b]{phase['number']} · {escape(phase['name'])}[/b]  [dim]{WORDS[aspect]}[/dim]")
            lines.append(cost_line(phase.get("cost_summary")))
            if track := steps_text(phase):
                lines.append(track)
            if spending := spending_text(phase):
                lines.append(escape(spending))
            if routing := phase.get("review_routing"):
                lines.append(f"[b]Assigned reviewers[/b] · review {routing['review']}")
                lines.extend(f"  {escape(path)}\n    {escape(', '.join(names))}" for path, names in routing["files"].items())
                lines.extend(f"  {escape(item['reviewer'])} carried from review {item['from_review']}"
                             for item in routing["carried"])
        detail.update("\n".join(lines))
        if self.model is None:
            return
        number = phase["number"] if phase else None
        self.show_activity(number)
        self.show_phase_findings(number)
        self.show_phase_calls(phase["operations"] if phase else [])
        self.show_phase_files(number)
        self.show_phase_docs(number if phase and phase.get("documentation") not in (None, "off") else None)

    def show_phase_findings(self, number: int | None) -> None:
        view = find_widget(self, "#phase-findings", Static)
        if view is None:
            return
        current = self.model["current"]
        if number is None:
            review = None
        elif current and current["number"] == number:
            review = current["review"]
        else:
            review = self.build.phase_review(number)
        findings = [f for f in (review or {}).get("findings", [])
                    if f.get("status", "open") not in NON_BLOCKING_FINDING_STATUSES]
        if not findings and number is not None:
            findings = [f for f in self.model["findings"]["open"] if f.get("phase") == number]
        lines = []
        for finding in sorted(findings, key=lambda f: -SEVERITY.get(f["severity"], 0)):
            location = finding["path"]
            if finding.get("line"):
                location += f":{finding['line']}"
            author = finding_author(finding)
            lines.append(f"{finding['severity']}  {finding['claim']}\n  {location}" + (f" · {author}" if author else ""))
        view.update("\n".join(lines) or PHASE_DETAIL_WORDS["no_findings"])

    def show_phase_calls(self, operations: list[dict[str, Any]]) -> None:
        view = find_widget(self, "#phase-calls", Static)
        if view is None:
            return
        lines = []
        status_aspect = {"completed": "clear", "started": "occupied", "unknown": "unknown", "failed": "danger"}
        for op in sorted(operations, key=lambda item: item.get("started_at") or ""):
            status = op["status"]
            call = f"  {glyph(status_aspect.get(status, 'pending'))} {escape(op.get('label') or op_words(op['kind']))} · "
            call += escape(OP_STATUS_WORDS.get(status, status))
            details = []
            if op.get("started_at"):
                start = datetime.fromisoformat(op["started_at"])
                end = datetime.fromisoformat(op["completed_at"]) if op.get("completed_at") else datetime.now(start.tzinfo)
                seconds = max(0, int((end - start).total_seconds()))
                hours, remainder = divmod(seconds, 3600)
                minutes, seconds = divmod(remainder, 60)
                duration = f"{hours}h {minutes:02}m" if hours else f"{minutes}m {seconds:02}s"
                details.extend((start.astimezone().strftime("%H:%M:%S"), duration))
            if digest := op.get("output_digest"):
                details.append(escape(digest[:12]))
            if details:
                call += "  [dim]" + "  ".join(details) + "[/dim]"
            if cost := op.get("cost"):
                call += f"\n    Flat charge {escape(cost['flat'])} · {escape(cost['reported'])}"
            lines.append(call)
        view.update("\n".join(lines) or PHASE_DETAIL_WORDS["no_calls"])

    def show_phase_files(self, number: int | None) -> None:
        empty = find_widget(self, "#phase-files-empty", Static)
        table = find_widget(self, "#phase-files", DataTable)
        if empty is None or table is None:
            return
        message = PHASE_DETAIL_WORDS["no_files"]
        try:
            files = self.build.phase_artifacts(number) if number is not None else []
        except OSError:
            files = []
            message = "The files could not be listed. Try again in a moment."
        empty.update(message)
        empty.display = not files
        table.display = bool(files)
        if files == self.phase_files:
            return
        selected = self.phase_files[table.cursor_row]["path"] if table.cursor_row < len(self.phase_files) else None
        self.phase_files = files
        table.clear()
        cursor = 0
        for index, file in enumerate(files):
            name = Text(" ".join(file["name"].splitlines()).replace("\t", " "), no_wrap=True)
            name.truncate(57, overflow="ellipsis")
            table.add_row(name, Text(f"{file['bytes']:,}", justify="right"), key=file["path"])
            if file["path"] == selected:
                cursor = index
        if files:
            table.move_cursor(row=cursor)

    @on(DataTable.RowSelected, "#phase-files")
    def open_phase_file(self, event: DataTable.RowSelected) -> None:
        if event.row_key not in event.data_table.rows:
            return
        path = event.row_key.value
        file = next(file for file in self.phase_files if file["path"] == path)
        try:
            text = self.build.read_artifact(file["path"])
        except (OSError, Refused, ValueError):
            text = "The file could not be read. It may have been cleaned up."
        self.push_screen(ReadOnlyPane(file["name"], text))

    def show_phase_docs(self, number: int | None) -> None:
        body = find_widget(self, "#phase-docs", Static)
        heading = find_widget(self, "#phase-docs-heading", Static)
        if body is None or heading is None:
            return
        heading.display = body.display = number is not None
        if number is None:
            body.update("")
            return
        try:
            results = self.build.documentation(number)["results"]
        except (OSError, Refused, ValueError):
            body.update("The docs report could not be read. Try again in a moment.")
            return
        if not results:
            body.update(PHASE_DETAIL_WORDS["no_docs"])
            return
        report = results[-1]
        lines = [report["file"]]
        if summary := report.get("summary"):
            lines.append(summary)
        if report.get("status") == "no_change" and report.get("reason"):
            lines.append(report["reason"])
        kinds = PHASE_DETAIL_WORDS["doc_change_kinds"]
        for change in report.get("changes") or []:
            kind = change.get("kind", "")
            lines.append(" · ".join(part for part in (change["path"], kinds.get(kind, kind), change.get("reflects")) if part))
        body.update("\n".join(lines))

    def show_activity(self, phase: int | None) -> None:
        flags_view = find_widget(self, "#activity-flags", Static)
        status_view = find_widget(self, "#activity-status", Static)
        table = find_widget(self, "#activity-table", DataTable)
        if flags_view is None or status_view is None or table is None:
            return
        rows, flags, message = [], [], ""
        if not (self.model.get("evidence") or {}).get("recording"):
            message = ACTIVITY_WORDS["off"]
        elif phase is not None:
            try:
                feed = self.build.activity(phase)
                rows = list(reversed(feed["rows"]))
                if not rows:
                    message = ACTIVITY_WORDS["empty"]
                elif feed["truncated"]:
                    message = ACTIVITY_WORDS["truncated"]
            except (OSError, ValueError):
                message = "The activity feed could not be read. Try again in a moment."
            if phase == self.model["state"]["current_phase"]:
                flags = (self.model["current"] or {}).get("evidence_flags") or []
            else:
                flags = self.build.activity_flags(phase)

        flag_lines = Text()
        for flag in flags:
            detail = flag.get("path") or flag.get("tool") or flag.get("operation")
            flag_lines.append("◆ ", style=CAUTION)
            flag_lines.append(ACTIVITY_WORDS["flag_words"].get(flag["flag"], flag["flag"]))
            if detail:
                flag_lines.append(f"  {detail}")
            flag_lines.append("\n")
        flag_lines.rstrip()
        for line, content in ((flags_view, flag_lines), (status_view, message)):
            line.update(content)
            line.display = bool(content)

        table.display = bool(rows)
        if phase == self.activity_phase and rows == self.activity_rows:
            return
        same_phase = phase == self.activity_phase
        cursor = table.cursor_row
        selected = self.activity_rows[cursor] if same_phase and cursor < len(self.activity_rows) else None
        previous = {(row["record"], row["seq"]) for row in self.activity_rows}
        self.activity_phase, self.activity_rows = phase, rows
        table.clear()
        for row in rows:
            at = datetime.fromisoformat(row["at"]).astimezone().strftime("%H:%M:%S") if row["at"] else ""
            kind = ACTIVITY_WORDS["kind_words"].get(row["kind"], row["kind"])
            source = ACTIVITY_WORDS["source_words"].get(row["source"], row["source"])
            values = (at, row.get("agent_label") or row["role"], kind, row["target"], row["exit_code"], source)
            cells = []
            for value, width in zip(values, ACTIVITY_WIDTHS):
                plain = str(value) if value is not None else ""
                cell = Text(" ".join(plain.splitlines()).replace("\t", " "), no_wrap=True)
                cell.truncate(width, overflow="ellipsis")
                cells.append(cell)
            if row["source"] == "observed":
                cells[-1].stylize("bold")
            if same_phase and (row["record"], row["seq"]) not in previous:
                highlighted = [cell.copy() for cell in cells]
                for cell in highlighted:
                    cell.stylize("reverse")
                key = table.add_row(*highlighted)

                def clear_highlight(key=key, cells=cells) -> None:
                    if self.is_running and table.is_attached and key in table.rows:
                        for column, cell in zip(table.columns, cells):
                            table.update_cell(key, column, cell)

                self.set_timer(1, clear_highlight)
            else:
                table.add_row(*cells)
        if rows:
            table.move_cursor(row=rows.index(selected) if selected in rows else 0)

    @on(DataTable.RowSelected, "#activity-table")
    def open_activity_record(self, event: DataTable.RowSelected) -> None:
        if event.row_key not in event.data_table.rows or self.activity_phase is None:
            return
        row = self.activity_rows[event.cursor_row]
        agent = row.get("agent_label") or row["role"]
        try:
            records = self.build.record(self.activity_phase, row["record"], row["seq"])
            text = "\n\n".join(f"{r['at']}  {r['stream']}{'  [redacted]' if r['redacted'] else ''}\n{r['text']}"
                                for r in records)
            if not records:
                kind = ACTIVITY_WORDS["kind_words"].get(row["kind"], row["kind"])
                source = ACTIVITY_WORDS["source_words"].get(row["source"], row["source"])
                text = f"{row['at']}  {agent}  {kind}  {source}\n{row['target']}"
            elif row.get("agent_label"):
                text = f"{agent}\n\n{text}"
        except (Refused, OSError, ValueError):
            text = "The record could not be read. It may have been cleaned up."
        self.push_screen(ActivityRecord(text))

    def render_ledger(self, m: dict[str, Any]) -> None:
        chain = find_widget(self, "#chain", Static)
        table = find_widget(self, "#ledger", DataTable)
        if chain is None or table is None:
            return
        audit = m["audit"]
        chain.update(
            f"{glyph('clear' if audit['ok'] else 'danger')} [b]{'History log intact' if audit['ok'] else 'History log damaged'}[/b]"
            f"  {audit['sequence']} events  [dim]latest {audit['head'][:16]}[/dim]")
        table.clear()
        for event in reversed(self.build.audit(max(0, audit["sequence"] - 300), 300)):
            payload = dict(event["payload"])
            phase = payload.pop("phase", "")
            if event["event_type"] == "checkpoint_approved":
                detail = Text.from_markup(f"[b #a259ff reverse] SIGNED [/] {escape(str(payload.get('scope', {}).get('checkpoint', '')))}")
            else:
                detail = "  ".join(f"{k}={v}" for k, v in payload.items())[:110]
            name = Text(event_words(event["event_type"]), style=f"bold {DANGER}" if event["event_type"] == "human_escalation" else
                        CLEAR if event["event_type"] == "phase_completed" else "")
            table.add_row(str(event["sequence"]), event["timestamp"][11:19], name, str(phase), detail)

    async def render_plan(self, m: dict[str, Any]) -> None:
        """The roadmap in the operator's words, as the web console's Plan view draws it."""
        view = find_widget(self, "#plan-view", VerticalScroll)
        if view is None:
            return
        await view.remove_children()
        if not self.is_running or not view.is_attached:
            return
        st, plan = m["state"], m.get("plan") or {}
        outcomes = {int(k): v for k, v in (plan.get("outcomes") or {}).items()}
        notes = {where: {int(k): v for k, v in ((plan.get("notes") or {}).get(where) or {}).items()} for where in ("before", "after")}
        aspect, word, _ = build_aspect(m)
        done, total, n = set(st.get("completed_phases") or []), len(m["phases"]), st.get("current_phase")
        if aspect == "occupied":
            say = f"Running phase {n}. {len(done)} of {total} phases clear."
        elif word == "Waiting for you":
            say = f"Waiting for you before phase {n}. {len(done)} of {total} phases clear."
        elif aspect == "danger":
            say = f"Stopped at phase {n}. {len(done)} of {total} phases clear."
        elif st.get("status") == "complete":
            say = f"Complete. All {total} phases clear."
        else:
            say = f"{len(done)} of {total} phases clear."
        lines = [f"{glyph(aspect)} [b]{escape(say)}[/b]"]
        if m.get("escalation"):
            e = m["escalation"]
            note = notes["before"].get(n) if e["code"] == "CHECKPOINT_REQUIRED" else None
            lines.append(f"  {glyph('caution' if aspect == 'caution' else 'danger')} "
                         + escape(f"Checkpoint before phase {n}: {note}" if note else e["meaning"])
                         + "  [dim]see Stop (3)[/dim]")
        if m.get("bootstrapped") and m.get("trust", {}).get("ok") is False:
            lines.append(f"  {glyph('caution')} The commit needs pinning again  [dim]see Setup (6)[/dim]")
        if len(lines) == 1:
            lines.append("  [dim]Nothing waits on you.[/dim]")
        lines.append("")
        cleared = 0
        while cleared < total and m["phases"][cleared]["number"] in done:
            cleared += 1
        fold = 3 < cleared < total and not plan.get("specialists")
        if fold:
            lines.append(f"{glyph('clear')}      [b]Phases 0 to {cleared - 1}[/b]  [dim]{cleared} clear; Phases (4) lists them[/dim]")
        final = (m.get("config") or {}).get("checkpoints", {}).get("mvp_completion")
        for p in m["phases"]:
            if fold and p["number"] < cleared:
                continue
            if p["checkpoint"]:
                waiting = n == p["number"] and (st.get("pending_approval") or (m.get("escalation") or {}).get("code") == "CHECKPOINT_REQUIRED")
                passed = p["number"] in done or (n == p["number"] and not waiting)
                mark = "caution" if waiting else "clear" if passed else "danger"
                text = notes["before"].get(p["number"])
                lines.append(f"{glyph(mark)}      Checkpoint before phase {p['number']}"
                             + (f"\n         [dim]{escape(text)}[/dim]" if text else ""))
            tags = "".join(f" [dim]\\[{escape(t)}][/dim]" for t in p["milestones"])
            lines.append(f"{glyph(p['aspect'])} {p['number']:>4}  [b]{escape(p['name'])}[/b]{tags}")
            if outcomes.get(p["number"]):
                lines.append(f"         {escape(outcomes[p['number']])}")
            lines.extend(f"         {escape(pick['name'])} · {escape(pick['reason'])}" for pick in p.get("specialists", []))
            if final == p["number"] and notes["after"].get(p["number"]):
                later = (n if n is not None else -1) > p["number"] or st.get("status") == "complete"
                lines.append(f"{glyph('clear' if p['number'] in done and later else 'danger')}      Checkpoint after phase "
                             f"{p['number']}\n         [dim]{escape(notes['after'][p['number']])}[/dim]")
        risks = plan.get("risks") or []
        if risks:
            lines += ["", f"[b]Accepted risks[/b]  [dim]{len(risks)} in docs/DISCOVERY_RISKS.md[/dim]"]
            lines += [f"  {escape(r.get('severity') or 'OPEN'):<8} {escape(r['id'])}  {escape(r['text'])}" for r in risks]
        if not plan.get("has_lines"):
            lines += ["", "[dim]docs/ROADMAP.md has no outcome lines yet; buildctl-discover writes them when a phase has an outcome.[/dim]"]
        await view.mount(Static("\n".join(lines)))
        if roster := plan.get("specialists"):
            await view.mount(Static("Specialist roster", classes="h2"), *[
                Button(f"{entry['name']} brief", id=f"specialist-brief-{index}", tooltip=entry.get("reason"))
                for index, entry in enumerate(roster)
            ])

    async def render_setup(self, m: dict[str, Any]) -> None:
        view = find_widget(self, "#setup-view", VerticalScroll)
        if view is None:
            return
        await view.remove_children()
        if not self.is_running or not view.is_attached:
            return
        t, iso = m["trust"], m["isolation"]
        rows = [
            ("danger" if m["config"]["error"] else "clear", "build.yaml", m["config"]["error"] or f"valid, from the {config_source(m['config']['source'])}"),
            ("clear" if t["ok"] else "danger", "Pinned commit",
             f"pinned to {t['governance_sha'][:12]}, {len(t['governed_files'])} pinned files" if t["ok"] else t["error"] or "nothing pinned yet"),
            ("clear" if iso["fresh"] else "caution" if iso["verified_at"] else "danger", "Sandbox",
             f"checked {ago(iso['verified_at'])}" if iso["fresh"] else iso["error"] or "not checked"),
            ("unknown", "Agent logins", "checked when each agent call starts"),
            ("clear" if m["bootstrapped"] else "pending", "Build",
             "created" if m["bootstrapped"] else "not created yet"),
        ]
        text = "\n".join(f"  {glyph(a)} [b]{name:<14}[/b] {escape(str(what))}" for a, name, what in rows)
        widgets: list[Any] = [Static("Readiness  [dim]in the order buildctl checks it[/dim]", classes="h2"), Static(text),
                              Static("What you can do", classes="h2")]
        widgets.extend(self.lever_widgets(m, SETUP_LEVERS, enabled_first=False))
        await view.mount(*widgets)

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        if event.button.id and event.button.id.startswith("specialist-brief-"):
            index = int(event.button.id.removeprefix("specialist-brief-"))
            roster = (self.model or {}).get("plan", {}).get("specialists", [])
            if index < len(roster):
                entry = roster[index]
                text = "\n\n".join(part for part in (entry.get("reason"), entry["brief"],
                                                   entry["brief_text"] or "Brief unavailable.") if part)
                self.push_screen(ReadOnlyPane(entry["name"], text))
            return
        if not event.button.id or not event.button.id.startswith("lever-"):
            return
        lever = self.levers_by_number.get(int(event.button.id.split("-", 1)[1]))
        if not lever or not lever["enabled"]:
            return
        if lever["action"] == "decide":
            self.push_screen(Decide(lever), lambda ruling: self.pull(lever, "", *ruling) if ruling else None)
        elif (lever["confirm"] or {}).get("kind") == "phase_cost":
            generation = self.model["state"]["generation"]
            self.push_screen(Confirm(lever), lambda typed: self.pull(lever, typed, generation=generation) if typed else None)
        elif lever["confirm"]:
            self.push_screen(Confirm(lever), lambda typed: self.pull(lever, typed) if typed else None)
        else:
            self.pull(lever, "")

    @work(thread=True, exclusive=True, group="pull")
    def pull(self, lever: dict[str, Any], typed: str, answer: str | None = None, text: str = "",
             generation: int | None = None) -> None:
        if generation is None:
            generation = self.model["state"]["generation"] if self.model else -1
        try:
            job = self.build.pull(lever["action"], generation=generation, confirm=typed, operation=lever_operation(lever),
                                  answer=answer, text=text)
            command = "buildctl " + " ".join(lever["argv"][:1])
            if job.detached:
                self.result = f"[{OCCUPIED}]▬[/] Started {command} as pid {job.pid}. It keeps running if you quit."
            elif job.returncode == 0:
                stamp = " [b #a259ff reverse] SIGNED [/]" if lever["confirm"] else ""
                self.result = f"[{CLEAR}]●[/] {escape(lever['label'])} done.{stamp}\n[dim]{escape(job.output[-600:])}[/dim]"
            else:
                self.result = f"[{DANGER}]■[/] {escape(lever['label'])} exited {job.returncode}.\n[dim]{escape(job.output[-600:])}[/dim]"
        except Refused as exc:
            self.result = f"[{DANGER}]■[/] {escape(str(exc))}"
        self.fingerprint = ""
        self.call_from_thread(self.notify, self.result.split("\n")[0], timeout=6)
        self.action_refresh()


def run(build: Build) -> None:
    BuildctlTUI(build).run()
