"""Small modal dialogs for the viewer."""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.suggester import SuggestFromList
from textual.widgets import Button, Input, Label, OptionList
from textual.widgets.option_list import Option


class InputModal(ModalScreen[str | None]):
    """Ask for one line of text (a speaker's name, an edited sentence). Dismisses with the text, or None.

    Names already in the speaker library autocomplete (the right arrow accepts a suggestion), so the
    same person is spelled the same way every time and their voice samples stay together.
    """
    BINDINGS = [("escape", "cancel", "Cancel")]
    CSS = """
    InputModal { align: center middle; }
    #dialog { width: 80; max-width: 95%; height: auto; border: round $primary; background: $surface; padding: 1 2; }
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


NameModal = InputModal  # same dialog; the old name reads better where it asks for a name


class ChoiceModal(ModalScreen[str | None]):
    """Pick one of several options. Dismisses with the chosen value, or None if cancelled."""
    BINDINGS = [("escape", "cancel", "Cancel")]
    CSS = """
    ChoiceModal { align: center middle; }
    #choice-dialog { width: 64; height: auto; max-height: 80%; border: round $primary; background: $surface; padding: 1 2; }
    #choice-dialog OptionList { height: auto; max-height: 16; margin-top: 1; }
    """

    def __init__(self, prompt: str, options: list[tuple[str, str]]):
        super().__init__()
        self.prompt, self.options = prompt, options  # options: (shown text, value)

    def compose(self) -> ComposeResult:
        with Vertical(id="choice-dialog"):
            yield Label(self.prompt)
            yield OptionList(*[Option(text, id=value) for text, value in self.options])

    def on_mount(self) -> None:
        options = self.query_one(OptionList)
        options.highlighted = 0
        options.focus()

    @on(OptionList.OptionSelected)
    def _picked(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)

    def action_cancel(self) -> None:
        self.dismiss(None)
