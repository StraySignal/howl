"""Export screen: pick a profile, title, date and placement, see exactly what will happen, then write it.

The preview is the real plan (`plan_export`), recomputed on every change, so what you see is what
gets written. Nothing is written until Export is pressed; the audio is extracted then.
"""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.suggester import SuggestFromList
from textual.widgets import Button, Checkbox, Input, Select, Static

from .draw import AMBER, HOT
from .footer import WrapFooter
from .look import Plate, caption
from .export import ExportError, ExportPlan, available_headings, execute, known_titles, plan_export, recording_time
from .profile_editor import ProfileEditor
from .profiles import ProfileError, init_example, load_profiles, profiles_path
from .session import Session

END_OF_NOTE = "__end__"   # Select value meaning "no heading: append at the end of the note"


class ExportScreen(Screen):
    BINDINGS = [Binding("escape", "cancel", "Back"), Binding("ctrl+s", "export", "Export")]
    CSS = """
    #row1, #row2, #row3, #buttons { height: auto; }
    #row1, #row2, #row3 { margin: 0 1 1 1; }
    #row1 > *, #row2 > *, #row3 > * { width: 1fr; margin-right: 2; }
    #row3 > Checkbox { margin-top: 1; }
    #preview-box { height: 1fr; margin: 0 1; }
    #msg { margin: 1 2; }
    #buttons { margin: 0 1; }
    #buttons Button { margin-right: 2; }
    """

    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.profiles: dict = {}
        self.profile_error = ""
        self.plan: ExportPlan | None = None   # latest successful plan (also what Export writes)
        self.error = ""                       # why there is no plan right now
        self.notice = ""                      # a failure message kept above the preview until the next change
        self.busy = False
        self._quiet = False                   # True while we change widgets ourselves, to ignore their events
        self.load_profiles()

    def load_profiles(self) -> None:
        try:
            self.profiles, self.profile_error = load_profiles(), ""
        except ProfileError as e:
            self.profiles, self.profile_error = {}, str(e)

    # ---- layout --------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Plate("EXPORT")
        if not self.profiles:
            path = profiles_path()
            has_content = path.exists() and bool(path.read_text().strip())
            hint = self.profile_error or (f"{path} has no [profiles.NAME] tables." if has_content else "No export profiles yet.")
            if not has_content and not self.profile_error:
                hint += f"\nCreate an example profile, then edit {path} for your vault."
            yield Static(Text(hint), id="msg")
            with Horizontal(id="buttons"):
                if not self.profile_error and not has_content:
                    yield Button("Create example profile", variant="primary", id="init")
                yield Button("Back", id="cancel")
            yield WrapFooter()
            return
        names = list(self.profiles)
        with Horizontal(id="row1"):
            yield Select([(n, n) for n in names], value=names[0], allow_blank=False, id="profile")
            yield Input(placeholder="Meeting name", id="title")
            yield Input(value=f"{recording_time(self.session):%Y-%m-%d}", id="date")
        with Horizontal(id="row2"):
            yield Select([("(end of note)", END_OF_NOTE)], value=END_OF_NOTE, allow_blank=False, id="heading")
            yield Select([("end of section", "end"), ("start of section", "start"), ("before heading", "before")],
                         value="end", allow_blank=False, id="placement")
        with Horizontal(id="row3"):
            yield Checkbox("Extract + embed audio", value=True, id="audio")
            yield Checkbox("Add speakers to people", value=False, id="people")
            yield Select([("embed before transcript", "before"), ("embed after transcript", "after")],
                         value="before", allow_blank=False, id="position")
        with VerticalScroll(id="preview-box", classes="boxed"):
            yield Static("", id="preview")
        with Horizontal(id="buttons"):
            yield Button("Export", variant="primary", id="export", disabled=True)
            yield Button("Edit profile", id="edit")
            yield Button("New profile", id="new")
            yield Button("Cancel", id="cancel")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.sub_title = "export transcript"
        if not self.profiles:
            return
        for wid, title in (("profile", "Profile"), ("title", "Title"), ("date", "Date (YYYY-MM-DD)"),
                           ("heading", "Under heading"), ("placement", "Placement"), ("position", "Audio embed")):
            caption(self.query_one(f"#{wid}"), title)
        self.query_one("#preview-box").border_title = "Preview"
        self.apply_profile_defaults()
        self.query_one("#title", Input).focus()

    # ---- state <-> widgets ---------------------------------------------------------

    @property
    def profile(self):
        return self.profiles[str(self.query_one("#profile", Select).value)]

    def apply_profile_defaults(self) -> None:
        """When the profile changes: load its audio/placement defaults and title suggestions."""
        p = self.profile
        self._quiet = True
        self.query_one("#placement", Select).value = p.placement
        self.query_one("#audio", Checkbox).value = p.audio
        self.query_one("#people", Checkbox).value = bool(p.people_property)
        self.query_one("#position", Select).value = p.audio_position
        self.query_one("#title", Input).suggester = SuggestFromList(known_titles(p), case_sensitive=False)
        self._quiet = False
        self.refresh_headings(preferred=p.heading)

    def parsed_date(self) -> datetime | None:
        raw = self.query_one("#date", Input).value.strip()
        try:
            d = datetime.strptime(raw, "%Y-%m-%d")
        except ValueError:
            return None
        return recording_time(self.session).replace(year=d.year, month=d.month, day=d.day)

    def refresh_headings(self, preferred: str | None = None) -> None:
        """List the headings of the note or template this export would go into, keeping the choice if possible."""
        when, title = self.parsed_date(), self.query_one("#title", Input).value.strip()
        sel = self.query_one("#heading", Select)
        current = preferred if preferred is not None else (None if sel.value == END_OF_NOTE else str(sel.value))
        heads = available_headings(self.session, self.profile, title or "untitled", when) if when else []
        options = [("(end of note)", END_OF_NOTE)] + [(f"{'#' * h.level} {h.text}", f"{'#' * h.level} {h.text}") for h in heads]
        values = {v for _, v in options}
        match = next((v for v in values if current and (v == current or v.lstrip("# ").casefold() == current.lstrip("# ").casefold())),
                     END_OF_NOTE)
        self._quiet = True
        sel.set_options(options)
        sel.value = match
        self._quiet = False
        self.refresh_preview()

    def refresh_preview(self) -> None:
        if self.busy:
            return
        title, when = self.query_one("#title", Input).value.strip(), self.parsed_date()
        self.plan, self.error, self.notice = None, "", ""
        if not title:
            self.error = "Enter a meeting name."
        elif when is None:
            self.error = "Date must be YYYY-MM-DD."
        else:
            heading = str(self.query_one("#heading", Select).value)
            profile = replace(self.profile, audio_position=str(self.query_one("#position", Select).value))
            try:
                self.plan = plan_export(
                    self.session, profile, title, when,
                    heading="" if heading == END_OF_NOTE else heading,   # "" = explicitly no heading
                    placement=str(self.query_one("#placement", Select).value),
                    audio=self.query_one("#audio", Checkbox).value,
                    people=self.query_one("#people", Checkbox).value)
            except (ExportError, ProfileError, KeyError, ValueError) as e:
                self.error = str(e)
        self.query_one("#preview", Static).update(self.render_plan())
        self.query_one("#export", Button).disabled = self.plan is None

    def render_plan(self) -> Text:
        out = Text()
        if self.notice:
            out.append(f"{self.notice}\n\n", style=f"bold {HOT}")
        if self.plan is None:
            out.append(self.error, style=f"bold {AMBER}")
            return out
        p = self.plan
        verb = {"create": "Create", "inject": "Add the transcript to", "replace": "Replace the earlier transcript in"}[p.action]
        out.append(f"{verb}\n", style="bold")
        out.append(f"  {p.note}\n")
        if p.audio_dst:
            out.append("Audio\n", style="bold")
            out.append(f"  {p.audio_dst}" + ("  (already exists, reused)" if p.audio_exists else "") + "\n")
        if p.action != "replace":
            where = f"{p.placement} of {p.heading!r}" if p.heading else "end of the note"
            out.append("Placement\n", style="bold")
            out.append(f"  {where}\n")
        if p.people_added:
            out.append("People\n", style="bold")
            out.append(f"  + {', '.join(p.people_added)}\n")
        for w in p.warnings:
            out.append(f"! {w}\n", style=AMBER)
        out.append("\nBlock\n", style="bold")
        for line in p.block[:14]:
            out.append(f"  {line[:150]}\n", style="dim")
        if len(p.block) > 14:
            out.append(f"  ... {len(p.block) - 14} more lines\n", style="dim")
        return out

    # ---- events --------------------------------------------------------------------

    @on(Select.Changed, "#profile")
    def _profile_changed(self) -> None:
        if not self._quiet:
            self.apply_profile_defaults()

    @on(Input.Changed, "#title")
    @on(Input.Changed, "#date")
    def _text_changed(self) -> None:
        if not self._quiet:
            self.refresh_headings()

    @on(Select.Changed, "#heading")
    @on(Select.Changed, "#placement")
    @on(Select.Changed, "#position")
    @on(Checkbox.Changed, "#audio")
    @on(Checkbox.Changed, "#people")
    def _option_changed(self) -> None:
        if not self._quiet:
            self.refresh_preview()

    @on(Input.Submitted)
    def _submitted(self) -> None:
        self.action_export()   # Enter in the title or date field exports (if the plan is valid)

    def reload_profiles(self, select: str | None = None) -> None:
        """Re-read profiles.toml after the editor saved or deleted one, keeping the rest of the form as it is."""
        self.load_profiles()
        if not self.profiles:
            self.refresh(recompose=True)
            return
        sel = self.query_one("#profile", Select)
        keep = select if select in self.profiles else (str(sel.value) if str(sel.value) in self.profiles else next(iter(self.profiles)))
        self._quiet = True
        sel.set_options([(n, n) for n in self.profiles])
        sel.value = keep
        self._quiet = False
        self.apply_profile_defaults()

    def _edited(self, saved: str | None) -> None:
        if saved is not None:                  # None = cancelled; "" = deleted; otherwise the saved name
            self.reload_profiles(saved or None)

    @on(Button.Pressed, "#edit")
    def _edit(self) -> None:
        self.app.push_screen(ProfileEditor(str(self.query_one("#profile", Select).value)), self._edited)

    @on(Button.Pressed, "#new")
    def _new(self) -> None:
        self.app.push_screen(ProfileEditor(None, base=str(self.query_one("#profile", Select).value)), self._edited)

    @on(Button.Pressed, "#init")
    def _init(self) -> None:
        try:
            init_example()
        except ProfileError as e:
            self.notify(str(e), severity="error")
            return
        self.load_profiles()
        self.refresh(recompose=True)
        self.call_after_refresh(self.on_mount)

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        if not self.busy:
            self.dismiss()

    @on(Button.Pressed, "#export")
    def action_export(self) -> None:
        if self.plan is None or self.busy:
            return
        self.busy = True
        self.query_one("#export", Button).disabled = True
        self.query_one("#preview", Static).update(Text("Exporting...", style="bold"))
        self.run_worker(self._run(self.plan), exclusive=True)

    async def _run(self, plan: ExportPlan) -> None:
        try:
            msgs = await asyncio.to_thread(execute, plan)   # audio extraction takes a few seconds
        except (ExportError, OSError) as e:
            self.busy = False
            self.refresh_preview()                      # re-plan: the world may have changed under us
            self.notice = f"Failed: {e}"
            self.query_one("#preview", Static).update(self.render_plan())
            return
        self.busy = False
        for m in msgs:
            self.notify(m, timeout=10)
        self.dismiss()
