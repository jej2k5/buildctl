"""Lessons tab and decision screen for the terminal."""
from __future__ import annotations

import asyncio

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Label, RadioButton, RadioSet, Static, TextArea

from . import lessons_view
from .actions import Build, Refused


def lesson_text(row: dict) -> str:
    lines = [row["body"], *row["details"]]
    if row.get("evidence"):
        lines.extend(["", "Evidence", *row["evidence"]])
    if checkout := row.get("checkout"):
        lines.append(f"Shared checkout {checkout}")
    return "\n".join(lines)


class LessonDecision(ModalScreen[dict | None]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    DEFAULT_CSS = """
    LessonDecision { align: center middle; }
    LessonDecision #ceremony { width: 76; max-width: 100%; max-height: 100%; }
    LessonDecision TextArea { height: 4; }
    LessonDecision #lesson-markdown { height: 9; }
    LessonDecision RadioSet { height: auto; }
    LessonDecision RadioButton { width: 100%; }
    """

    def __init__(self, draft: dict):
        super().__init__()
        self.draft = draft

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="ceremony"):
            yield Label("Decide this draft")
            yield Static(self.draft["title"], markup=False)
            with RadioSet(id="lesson-answer"):
                for key, label, hint in lessons_view.ANSWERS:
                    yield RadioButton(f"{label}  [dim]{hint}[/dim]", name=key)
            yield Label("Revised lesson (Markdown)", id="lesson-edit-label")
            yield TextArea(self.draft["markdown"], id="lesson-markdown")
            yield Label("A note for the record (optional)")
            yield TextArea(id="lesson-note")
            with Horizontal(classes="buttons"):
                yield Button("Record my decision", id="lesson-sign", variant="primary", disabled=True)
                yield Button("Cancel", id="lesson-cancel")

    def on_mount(self) -> None:
        self.show_edit(False)

    def show_edit(self, visible: bool) -> None:
        self.query_one("#lesson-edit-label").display = visible
        self.query_one("#lesson-markdown").display = visible

    @on(RadioSet.Changed)
    def choose(self, event: RadioSet.Changed) -> None:
        self.show_edit(event.pressed.name == "edit")
        self.query_one("#lesson-sign", Button).disabled = False

    @on(Button.Pressed, "#lesson-sign")
    def sign(self) -> None:
        selected = self.query_one(RadioSet).pressed_button
        if selected is not None:
            self.dismiss({
                "action": selected.name, "draft": self.draft["id"], "nonce": self.draft["nonce"],
                "markdown": self.query_one("#lesson-markdown", TextArea).text,
                "note": self.query_one("#lesson-note", TextArea).text,
            })

    @on(Button.Pressed, "#lesson-cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)


class LessonRetirement(ModalScreen[dict | None]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    DEFAULT_CSS = """
    LessonRetirement { align: center middle; }
    LessonRetirement VerticalScroll { width: 76; max-width: 100%; max-height: 100%; }
    LessonRetirement TextArea { height: 4; }
    """

    def __init__(self, lesson: dict):
        super().__init__()
        self.lesson = lesson

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="lesson-card"):
            yield Static(f"Retire {self.lesson['id']} · {self.lesson['title']}", markup=False)
            yield Label("Reason for retiring this lesson")
            yield TextArea(id="retirement-reason")
            with Horizontal(classes="buttons"):
                yield Button("Queue retirement", id="retirement-confirm", disabled=True)
                yield Button("Cancel", id="retirement-cancel")

    @on(TextArea.Changed, "#retirement-reason")
    def reason_changed(self, event: TextArea.Changed) -> None:
        self.query_one("#retirement-confirm", Button).disabled = not event.text_area.text.strip()

    @on(Button.Pressed, "#retirement-confirm")
    def confirm(self) -> None:
        reason = self.query_one("#retirement-reason", TextArea).text
        self.dismiss({"action": "retire", "id": self.lesson["id"], "reason": reason})

    @on(Button.Pressed, "#retirement-cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)


class LessonsPane(VerticalScroll):
    DEFAULT_CSS = """
    LessonsPane #lessons-list { height: auto; }
    LessonsPane .lesson-card { border: solid $panel-lighten-2; padding: 0 1; margin-bottom: 1; height: auto; }
    LessonsPane Static { height: auto; }
    """

    def __init__(self, build: Build):
        super().__init__(id="lessons-view")
        self.build = build
        self.data = None
        self.busy = False

    def compose(self) -> ComposeResult:
        yield Button("Refresh lessons", id="lessons-refresh")
        yield Static("", id="lessons-result", markup=False)
        yield Vertical(id="lessons-list")

    @work(group="lessons")
    async def refresh_lessons(self) -> None:
        if self.busy:
            return
        refresh = self.query_one("#lessons-refresh", Button)
        self.busy = True
        refresh.disabled = True
        try:
            await self.read_lessons()
        finally:
            refresh.disabled = False
            self.busy = False

    async def read_lessons(self) -> None:
        try:
            data = await asyncio.to_thread(lessons_view.view, self.build)
        except Refused as exc:
            self.data = None
            panel = self.query_one("#lessons-list", Vertical)
            await panel.remove_children()
            await panel.mount(Static(str(exc), markup=False))
            return
        if data == self.data:
            return
        self.data = data
        panel = self.query_one("#lessons-list", Vertical)
        await panel.remove_children()
        widgets = [Label("Drafts waiting for a decision", classes="h2")]
        for index, row in enumerate(data["drafts"]):
            widgets.append(Vertical(
                Label(row["title"], markup=False), Static(lesson_text(row), markup=False),
                Button("Decide…", id=f"lesson-decide-{index}"), classes="lesson-card",
            ))
        if not data["drafts"]:
            widgets.append(Static("No lesson drafts are waiting for a decision."))
        widgets.append(Label("Waiting to be applied", classes="h2"))
        for row in data["pending"]:
            widgets.append(Vertical(
                Label(f"{row['id']} · {row['title']}", markup=False),
                Static(lesson_text(row), markup=False), classes="lesson-card",
            ))
        if not data["pending"]:
            widgets.append(Static("No lessons are waiting to be applied."))
        if data["pending"] and data["apply_allowed"] is True:
            widgets.append(Button("Apply pending lessons", id="lessons-apply", variant="primary"))
        elif data["apply_reason"]:
            widgets.append(Static(data["apply_reason"], markup=False))
        widgets.extend(self.catalog_cards(data))
        widgets.extend(self.suggestion_cards(data))
        await panel.mount(*widgets)

    def catalog_cards(self, data: dict) -> list:
        widgets = [Label("Project and shared lessons", classes="h2")]
        if data["lesson_message"]:
            widgets.append(Static(data["lesson_message"], markup=False))
        elif not data["lessons"]:
            widgets.append(Static("No lessons found."))
        for index, row in enumerate(data["lessons"]):
            items = [Static(f"{row['id']} · {row['title']}", markup=False)]
            items.extend(Static(line, markup=False) for line in row["details"])
            if row["can_retire"]:
                items.append(Button("Retire…", id=f"lesson-retire-{index}"))
            widgets.append(Vertical(*items, classes="lesson-card"))
        return widgets

    def suggestion_cards(self, data: dict) -> list:
        widgets = [Label("Suggestions to share", classes="h2")]
        if data["suggestion_message"]:
            widgets.append(Static(data["suggestion_message"], markup=False))
        elif not data["suggestions"]:
            widgets.append(Static("No lessons are suggested for sharing."))
        for index, row in enumerate(data["suggestions"]):
            widgets.append(Vertical(
                Static(f"{row['lesson_id']} · {row['title']}", markup=False),
                Static(f"Share as {row['shared_id']}", markup=False),
                *(Static(line, markup=False) for line in row["evidence"]),
                Horizontal(
                    Button("Approve sharing", id=f"suggestion-approve-{index}"),
                    Button("Decline", id=f"suggestion-decline-{index}"),
                    classes="buttons",
                ),
                classes="lesson-card",
            ))
        return widgets

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if self.busy:
            return
        key = event.button.id or ""
        if key == "lessons-refresh":
            self.refresh_lessons()
        elif key == "lessons-apply" and self.data and self.data["apply_allowed"] is True:
            self.submit({"action": "apply"})
        elif key.startswith("lesson-decide-") and self.data:
            index = int(key.removeprefix("lesson-decide-"))
            self.app.push_screen(LessonDecision(self.data["drafts"][index]), self.submit)
        elif key.startswith("lesson-retire-") and self.data:
            row = self.data["lessons"][int(key.removeprefix("lesson-retire-"))]
            self.app.push_screen(LessonRetirement(row), self.submit)
        elif key.startswith("suggestion-") and self.data:
            action, index = key.rsplit("-", 1)
            row = self.data["suggestions"][int(index)]
            self.submit({"action": action, "id": row["id"], "nonce": row["nonce"]})

    @work(group="lessons")
    async def submit(self, answer: dict | None) -> None:
        if answer is None or self.busy:
            return
        result = self.query_one("#lessons-result", Static)
        self.busy = True
        try:
            self.scroll_home(animate=False)
            result.update("Recording your action…")
            response = await asyncio.to_thread(lessons_view.act, self.build, answer)
            result.update(response["message"])
        except Refused as exc:
            result.update(str(exc))
        finally:
            try:
                await self.read_lessons()
            finally:
                self.busy = False
