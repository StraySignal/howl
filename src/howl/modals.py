"""Small modal dialogs for the viewer."""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.suggester import SuggestFromList
from textual.widgets import Button, Input, Label


class NameModal(ModalScreen[str | None]):
    """Ask for a speaker's name. Dismisses with the text, or None if cancelled.

    Names already in the speaker library autocomplete (Tab or right arrow accepts), so the
    same person is spelled the same way every time and their voice samples stay together.
    """
    BINDINGS = [("escape", "cancel", "Cancel")]
    CSS = """
    NameModal { align: center middle; }
    #dialog { width: 60; height: auto; border: round $primary; background: $surface; padding: 1 2; }
    #dialog Horizontal { height: auto; margin-top: 1; }
    #dialog Button { margin-right: 2; }
    """

    def __init__(self, prompt: str, value: str = "", known_names: list[str] | None = None, hint: str = ""):
        super().__init__()
        self.prompt, self.value, self.known_names, self.hint = prompt, value, known_names or [], hint

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self.prompt)
            yield Input(value=self.value, id="name",
                        suggester=SuggestFromList(self.known_names, case_sensitive=False) if self.known_names else None)
            if self.hint:
                yield Label(self.hint, id="hint")
            with Horizontal():
                yield Button("OK", variant="primary", id="ok")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    @on(Button.Pressed, "#ok")
    @on(Input.Submitted)
    def _ok(self) -> None:
        self.dismiss(self.query_one(Input).value)

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)
