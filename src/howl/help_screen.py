"""A short, always-available key reference."""
from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import Screen
from textual.widgets import Markdown

from .footer import WrapFooter
from .look import Plate

HELP = """\
# Howl: keys and where to look

## Everywhere
| Key | |
|---|---|
| **Esc** | Back (to the previous screen, ultimately the menu) |
| **Ctrl+Q** | Quit (asks first if a transcription is running) |
| **→** in a path box | Accept the grey suggestion |

## Main menu
Press the letter shown next to an item, or move with the arrow keys and press **Enter**.
| Key | |
|---|---|
| **t** | Transcribe one recording: choose where the files go, or export into your notes |
| **q** | Transcribe many: a queue, each file with its own folder or profile |
| **p** | Past transcripts: reopen, edit, name speakers, export |
| **o** | Open a transcript from disk |
| **s** | Speaker library: who Howl knows; rename, remove, move to another computer |
| **e**, **n** | Export profiles: edit, copy, delete; make a new one |
| **c** | Settings and a health check of this computer |
| **u** | Guided setup (the wizard) |
| **?**, **x** | This help; quit |

## Choosing files and folders (the **…** buttons)
| Key | |
|---|---|
| **↑ ↓** | Move in the middle column |
| **→** / **←** | Into the highlighted folder / up a level |
| **Enter** | Select (a folder stands for the recordings inside it) |
| **Space**, **a** | Mark the item, mark every recording here |
| **c** | (folder mode) choose the folder you're in |
| **.**, **~** | Show hidden folders, jump home |

## Reviewing a transcript
| Key | |
|---|---|
| **p**, **s** | Play the line (or a speaker sample), stop |
| **n**, **a**, **x**, **r** | Name the speaker, accept a match, "not them", re-match |
| **m** | Merge a speaker into another |
| **e**, **g** | Edit the text, give the line to another speaker |
| **j**, **J**, **A**, **u**, **T** | Join with next, join this turn, join every turn, split, tidy into blocks |
| **d**, **D** | Delete the line, delete the speaker's whole turn (Ctrl+Z brings it back) |
| **g**, **m** | ...and pick **crowd** to mark chatter as unimportant: it has no voice profile and is never linked as a person |
| **Ctrl+Z**, **Ctrl+Y** | Undo, redo |
| **E** | Export to a note |
| **L** | Find the original recording |
| **f**, **Tab** | Filter to one speaker, switch pane |

## Documentation
The full guides are in the `docs` folder of the Howl repository: start with `docs/README.md`.
On the command line, `howl --help` lists every command and `howl doctor` checks this computer.
"""


class HelpScreen(Screen):
    BINDINGS = [Binding("escape", "back", "Back")]

    def compose(self) -> ComposeResult:
        yield Plate("HELP")
        with VerticalScroll():
            yield Markdown(HELP)
        yield WrapFooter()

    def on_mount(self) -> None:
        self.sub_title = "help"

    def action_back(self) -> None:
        self.app.pop_screen()
