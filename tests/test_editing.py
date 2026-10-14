"""Section editing: edit text, reassign, join / split. Session logic and the viewer keys."""
import asyncio
import json

import numpy as np
import pytest
from textual.widgets import OptionList

from howl.library import SpeakerLibrary
from howl.modals import ChoiceModal, InputModal
from howl.session import Session
from howl.tui import HowlApp
from howl.viewer import ResultScreen
from howl.transcript import make_section


def sec(start, end, speaker, *sentences):
    """A section with one part per sentence, times spread evenly."""
    step = (end - start) / len(sentences)
    parts = [{"start": start + i * step, "end": start + (i + 1) * step, "text": t} for i, t in enumerate(sentences)]
    return make_section(speaker, parts)


def make_result() -> dict:
    return {
        "source": "meeting.mp4", "model": "small", "language": "en",
        "speakers": {"SPEAKER_00": {"name": None, "score": None, "manual": False},
                     "SPEAKER_01": {"name": None, "score": None, "manual": False}},
        "embeddings": {"SPEAKER_00": [1.0, 0.0], "SPEAKER_01": [0.0, 1.0]},
        "utterances": [
            sec(0.0, 2.0, "SPEAKER_00", "Hello there."),            # 0
            sec(2.0, 4.0, "SPEAKER_00", "How are you?"),            # 1
            sec(4.0, 5.0, "SPEAKER_00", "Fine thanks."),            # 2
            sec(5.0, 6.0, "SPEAKER_01", "Yeah."),                   # 3
            sec(6.0, 8.0, "SPEAKER_00", "Right."),                  # 4
        ],
    }


@pytest.fixture
def result_file(tmp_path):
    p = tmp_path / "meeting.json"
    p.write_text(json.dumps(make_result()))
    return p


# ---- edit text ---------------------------------------------------------------------

def test_edit_text_same_sentence_count_keeps_timings(result_file):
    s = Session(result_file)
    assert s.edit_text(0, "  Hello,   there! ") == "text updated"
    assert s.sections[0]["text"] == "Hello, there!"
    assert (s.sections[0]["parts"][0]["start"], s.sections[0]["parts"][0]["end"]) == (0.0, 2.0)
    assert Session(result_file).sections[0]["text"] == "Hello, there!"           # saved


def test_edit_text_changing_sentence_count_respreads_timing(result_file):
    s = Session(result_file)
    s.edit_text(0, "Hello there. And welcome.")
    parts = s.sections[0]["parts"]
    assert [p["text"] for p in parts] == ["Hello there.", "And welcome."]
    assert parts[0]["start"] == 0.0 and abs(parts[-1]["end"] - 2.0) < 0.01 and parts[0]["end"] < parts[1]["end"]


def test_edit_text_empty_or_unchanged_does_nothing(result_file):
    s = Session(result_file)
    assert s.edit_text(0, "   ") == "text can't be empty"
    assert s.edit_text(0, "Hello there.") == "no change"
    assert not (result_file.parent / "meeting.json.orig").exists()               # nothing was saved


# ---- reassign ----------------------------------------------------------------------

def test_reassign_moves_section(result_file):
    s = Session(result_file)
    assert s.reassign(3, "SPEAKER_00") .startswith("moved to SPEAKER_00")
    assert s.sections[3]["speaker"] == "SPEAKER_00" and "SPEAKER_01" not in s.labels()   # 01 had only that one
    assert s.reassign(0, "SPEAKER_00") == "already that speaker"


def test_reassign_removing_last_section_drops_speaker_and_its_library_sample(result_file):
    s = Session(result_file)
    s.rename("SPEAKER_01", "Bob")
    assert SpeakerLibrary().names() == ["Bob"]
    msg = s.reassign(3, "SPEAKER_00")
    assert "SPEAKER_01 has no sections left and was removed" in msg
    assert SpeakerLibrary().names() == [] and "SPEAKER_01" not in s.result["embeddings"]


def test_reassign_to_new_speaker_has_no_voice_data(result_file):
    s = Session(result_file)
    label = s.new_speaker()
    assert label == "SPEAKER_02"
    s.reassign(1, label)
    assert s.sections[1]["speaker"] == "SPEAKER_02" and not s.stats(label)["has_voice"]
    assert "not enrolled" in s.rename(label, "Carol")


# ---- join / split ------------------------------------------------------------------

def test_join_merges_parts_under_first_timecode(result_file):
    s = Session(result_file)
    assert s.join(0) == "joined with the next section"
    j = s.sections[0]
    assert j["text"] == "Hello there. How are you?" and j["start"] == 0.0 and j["end"] == 4.0
    assert [p["text"] for p in j["parts"]] == ["Hello there.", "How are you?"]
    assert len(s.sections) == 4
    md = (result_file.parent / "meeting.md").read_text() if (result_file.parent / "meeting.md").exists() else ""
    assert md == "" or md.count("Hello there.") == 1


def test_join_refuses_different_speaker_and_end_of_list(result_file):
    s = Session(result_file)
    assert "next section is SPEAKER_01" in s.join(2)
    assert s.join(4) == "no section after this one"
    assert len(s.sections) == 5 and not (result_file.parent / "meeting.json.orig").exists()


def test_join_turn_stops_at_speaker_change(result_file):
    s = Session(result_file)
    assert s.join_turn(0) == "joined 3 sections"
    assert s.sections[0]["text"] == "Hello there. How are you? Fine thanks." and s.sections[0]["end"] == 5.0
    assert [x["speaker"] for x in s.sections] == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"]
    assert "different speaker" in s.join_turn(0)


def test_split_restores_sentences_and_roundtrips(result_file):
    s = Session(result_file)
    before = [(x["start"], x["end"], x["text"]) for x in s.sections]
    s.join_turn(0)
    assert s.split(0) == "split into 3 sections"
    assert [(x["start"], x["end"], x["text"]) for x in s.sections] == before
    assert s.split(0) == "already a single sentence"


def test_output_files_follow_edits(result_file):
    (result_file.parent / "meeting.md").write_text("x")        # an existing rendering gets refreshed on save
    s = Session(result_file)
    s.join_turn(0)
    md = (result_file.parent / "meeting.md").read_text()
    assert md.count("**SPEAKER_00**") == 2 and "Hello there. How are you? Fine thanks." in md


# ---- viewer keys -------------------------------------------------------------------

def drive(js, steps):
    async def go():
        app = HowlApp(str(js))
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
            await steps(app, app.screen, pilot)
    asyncio.run(go())


def texts(screen):
    return [x["text"] for x in screen.session.sections]


def test_viewer_edit_text(result_file):
    async def steps(app, screen, pilot):
        await pilot.press("e")
        await pilot.pause()
        assert isinstance(app.screen, InputModal) and app.screen.value == "Hello there."
        await pilot.press("end", "ctrl+u", *"Hi all.", "enter")   # ctrl+u clears back to the line start
        await pilot.pause()
        assert texts(screen)[0] == "Hi all." and isinstance(app.screen, ResultScreen)
    drive(result_file, steps)


def test_viewer_join_split_and_selection_follows(result_file):
    async def steps(app, screen, pilot):
        await pilot.press("down")                        # on section 1
        await pilot.press("j")
        await pilot.pause()
        assert texts(screen)[1] == "How are you? Fine thanks." and len(texts(screen)) == 4
        assert screen.highlighted_section() == 1         # still on the joined section
        await pilot.press("u")
        await pilot.pause()
        assert len(texts(screen)) == 5 and screen.highlighted_section() == 1
        await pilot.press("up", "J")                     # whole turn from section 0
        await pilot.pause()
        assert texts(screen)[0] == "Hello there. How are you? Fine thanks." and len(texts(screen)) == 3
        assert screen.query_one("#sections", OptionList).option_count == 3
    drive(result_file, steps)


def test_viewer_join_into_other_speaker_is_refused(result_file):
    async def steps(app, screen, pilot):
        await pilot.press("down", "down", "j")           # section 2 is followed by SPEAKER_01's
        await pilot.pause()
        assert len(texts(screen)) == 5 and any("reassign it first" in n.message for n in app._notifications)
    drive(result_file, steps)


def test_viewer_reassign_to_new_speaker(result_file):
    async def steps(app, screen, pilot):
        await pilot.press("down", "down", "down")        # SPEAKER_01's "Yeah."
        await pilot.press("g")
        await pilot.pause()
        assert isinstance(app.screen, ChoiceModal)
        assert [o.id for o in app.screen.query_one(OptionList).options] == ["SPEAKER_00", "CROWD", "__new__"]
        await pilot.press("down", "down", "enter")       # "(new speaker)", after the crowd option
        await pilot.pause()
        assert screen.session.sections[3]["speaker"] == "SPEAKER_02"
        assert screen.session.labels() == ["SPEAKER_00", "SPEAKER_02"]   # SPEAKER_01 had only that section
    drive(result_file, steps)


def test_viewer_reassign_to_existing_speaker_and_cancel(result_file):
    async def steps(app, screen, pilot):
        await pilot.press("down", "down", "down", "g")
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert screen.session.sections[3]["speaker"] == "SPEAKER_01"     # cancelled: unchanged
        await pilot.press("g", "enter")                                  # first option: SPEAKER_00
        await pilot.pause()
        assert screen.session.sections[3]["speaker"] == "SPEAKER_00"
        assert screen.highlighted_section() == 3
    drive(result_file, steps)


# ---- delete ------------------------------------------------------------------------

def test_delete_section_removes_it_and_is_undoable(result_file):
    s = Session(result_file)
    assert s.delete(1) == "deleted the section"
    assert [x["text"] for x in s.sections] == ["Hello there.", "Fine thanks.", "Yeah.", "Right."]
    assert [x["text"] for x in Session(result_file).sections] == ["Hello there.", "Fine thanks.", "Yeah.", "Right."]   # saved
    assert s.undo() == "undid: delete section" and len(s.sections) == 5 and s.sections[1]["text"] == "How are you?"
    assert s.redo() == "redid: delete section" and len(s.sections) == 4


def test_deleting_a_speakers_last_section_removes_the_speaker_and_its_library_sample(result_file):
    s = Session(result_file)
    s.rename("SPEAKER_01", "Bob")
    assert SpeakerLibrary().names() == ["Bob"]
    msg = s.delete(3)
    assert "SPEAKER_01 has no sections left and was removed" in msg
    assert SpeakerLibrary().names() == [] and s.labels() == ["SPEAKER_00"] and "SPEAKER_01" not in s.result["embeddings"]
    s.undo()
    assert s.labels() == ["SPEAKER_00", "SPEAKER_01"] and SpeakerLibrary().names() == ["Bob"]       # undo restores both


def test_delete_turn_removes_the_whole_run_around_the_section(result_file):
    s = Session(result_file)
    assert s.delete_turn(1) == "deleted 3 section(s)"            # 0, 1, 2 are one speaker's run
    assert [x["text"] for x in s.sections] == ["Yeah.", "Right."]
    msg = s.delete_turn(0)                                       # "Yeah." is SPEAKER_01's only line: they go with it
    assert msg.startswith("deleted 1 section(s)") and "SPEAKER_01 has no sections left" in msg and [x["text"] for x in s.sections] == ["Right."]


def test_the_last_section_cant_be_deleted(result_file):
    s = Session(result_file)
    s.delete(4), s.delete(3), s.delete(2), s.delete(1)
    assert s.delete(0) == "can't delete the only section" and len(s.sections) == 1
    only = Session(result_file)
    assert only.delete_turn(0) == "can't delete every section" and len(only.sections) == 1


def test_viewer_delete_and_delete_turn(result_file):
    async def steps(app, screen, pilot):
        await pilot.press("down", "down", "d")                    # "Fine thanks."
        await pilot.pause()
        assert [x["text"] for x in screen.session.sections] == ["Hello there.", "How are you?", "Yeah.", "Right."]
        assert screen.highlighted_section() == 2                  # the cursor stays put on the next line
        await pilot.press("ctrl+z")
        await pilot.pause()
        assert len(screen.session.sections) == 5
        await pilot.press("up", "D")                              # the first speaker's whole opening turn
        await pilot.pause()
        assert [x["text"] for x in screen.session.sections] == ["Yeah.", "Right."]
    drive(result_file, steps)


# ---- crowd ("unimportant") speaker --------------------------------------------------

def test_reassigning_to_the_crowd_creates_it_without_a_voice_or_library_sample(result_file):
    from howl.session import CROWD
    s = Session(result_file)
    s.rename("SPEAKER_00", "Alice")
    n_samples = len(SpeakerLibrary().people["Alice"])
    msg = s.reassign(2, CROWD)
    assert msg.startswith("moved to Crowd") and "not used for speaker profiles" in msg
    assert s.sections[2]["speaker"] == CROWD and s.display_name(CROWD) == "Crowd"
    assert CROWD not in s.result["embeddings"] and not s.stats(CROWD)["has_voice"] and s.stats(CROWD)["crowd"]
    assert s.speakers[CROWD]["manual"] is True                                  # library matching never touches it
    assert len(SpeakerLibrary().people["Alice"]) == n_samples and "Crowd" not in SpeakerLibrary().names()


def test_the_crowd_cant_be_named_accepted_or_cleared_and_rematch_leaves_it_alone(result_file):
    from howl.session import CROWD, CROWD_MSG
    s = Session(result_file)
    s.reassign(3, CROWD)
    assert s.rename(CROWD, "Bob") == CROWD_MSG and s.accept(CROWD) == CROWD_MSG and s.clear_name(CROWD) == CROWD_MSG
    assert SpeakerLibrary().names() == [] and s.speakers[CROWD]["name"] == "Crowd"
    s.rematch()
    assert s.speakers[CROWD]["name"] == "Crowd"


def test_the_crowd_goes_away_when_empty_and_undo_brings_it_back(result_file):
    from howl.session import CROWD
    s = Session(result_file)
    s.reassign(3, CROWD)
    s.reassign(3, "SPEAKER_00")
    assert CROWD not in s.speakers                                              # no lines left, so no crowd
    s.undo()
    assert s.sections[3]["speaker"] == CROWD and CROWD in s.speakers
    s.undo()
    assert CROWD not in s.speakers and s.sections[3]["speaker"] == "SPEAKER_01"


def test_merging_a_speaker_into_the_crowd_drops_their_voice_and_library_sample(result_file):
    from howl.session import CROWD
    s = Session(result_file)
    s.rename("SPEAKER_01", "Bob")
    assert SpeakerLibrary().names() == ["Bob"]
    msg = s.merge("SPEAKER_01", CROWD)
    assert msg.startswith("merged SPEAKER_01 into CROWD")
    assert SpeakerLibrary().names() == [] and "SPEAKER_01" not in s.speakers and s.sections[3]["speaker"] == CROWD
    assert CROWD not in s.result["embeddings"] and s.speakers[CROWD]["name"] == "Crowd"


def test_merging_the_crowd_into_a_speaker_does_not_hand_over_the_name(result_file):
    from howl.session import CROWD
    s = Session(result_file)
    s.reassign(3, CROWD)
    s.merge(CROWD, "SPEAKER_00")
    assert CROWD not in s.speakers and s.speakers["SPEAKER_00"]["name"] is None
    assert all(x["speaker"] == "SPEAKER_00" for x in s.sections)


def test_the_crowd_is_never_added_to_a_notes_people_list(result_file):
    from howl.export import speaker_names
    from howl.session import CROWD
    s = Session(result_file)
    s.rename("SPEAKER_00", "Alice")
    s.reassign(3, CROWD)
    assert speaker_names(s) == ["Alice"]


def test_viewer_offers_the_crowd_when_giving_a_line_away_and_when_merging(result_file):
    from howl.session import CROWD

    async def steps(app, screen, pilot):
        await pilot.press("down", "down", "down", "g")                 # SPEAKER_01's "Yeah."
        await pilot.pause()
        assert isinstance(app.screen, ChoiceModal)
        ids = [o.id for o in app.screen.query_one(OptionList).options]
        assert ids == ["SPEAKER_00", CROWD, "__new__"]
        await pilot.press("down", "enter")                             # the crowd option
        await pilot.pause()
        assert screen.session.sections[3]["speaker"] == CROWD
        await pilot.press("g")                                         # a crowd line: it can be given back, no second crowd option
        await pilot.pause()
        assert CROWD not in [o.id for o in app.screen.query_one(OptionList).options]
        await pilot.press("escape")
    drive(result_file, steps)


# ---- join all turns, and the cursor staying in view after an edit -------------------------------

def test_join_all_turns_ignores_the_word_and_pause_limits(result_file):
    s = Session(result_file)
    s.result["utterances"][1]["start"], s.result["utterances"][1]["end"] = 500.0, 501.0       # a very long pause
    for u in s.result["utterances"][1:3]:
        u["text"] = "word " * 60                                                              # far over 80 words together
    assert s.tidy() == "nothing to tidy"                                                       # tidy keeps the pause and word caps
    n = len(s.sections)
    msg = s.join_all_turns()
    assert msg.startswith("joined all turns") and [x["speaker"] for x in s.sections] == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"]
    assert len(s.sections) < n and len(s.sections[0]["parts"]) == 3
    assert s.join_all_turns() == "every turn is already one section"
    s.undo()
    assert len(s.sections) == n                                                                # one undo step


def many_sections_result(n=60):
    def one(i):
        return sec(i * 2.0, i * 2.0 + 1.5, "SPEAKER_00" if (i // 4) % 2 == 0 else "SPEAKER_01", f"Line number {i}.")
    r = make_result()
    r["utterances"] = [one(i) for i in range(n)]
    return r


def test_viewer_join_all_turns_key_and_tidy_all(tmp_path):
    p = tmp_path / "m.json"
    p.write_text(json.dumps(many_sections_result(16)))

    async def steps(app, screen, pilot):
        assert len(screen.session.sections) == 16
        await pilot.press("A")
        await pilot.pause()
        assert len(screen.session.sections) == 4                                   # 4 runs of 4 lines
        await pilot.press("ctrl+z", "T")
        await pilot.pause()
        assert isinstance(app.screen, InputModal)
        app.screen.query_one("Input").value = "all"
        await pilot.press("enter")
        await pilot.pause()
        assert len(screen.session.sections) == 4
    drive(p, steps)


def test_the_cursor_keeps_context_below_it_after_joining(tmp_path):
    p = tmp_path / "m.json"
    p.write_text(json.dumps(many_sections_result(60)))

    async def steps(app, screen, pilot):
        listing = screen.query_one("#sections", OptionList)
        for _ in range(40):                                   # walk down until the cursor is on the bottom row of the view
            await pilot.press("down")
        await pilot.pause()
        height = listing.scrollable_content_region.height
        assert listing._index_to_line[listing.highlighted] - int(listing.scroll_y) >= height - 2
        await pilot.press("j")                                # join with the next line (same speaker)
        await pilot.pause()
        await pilot.pause()
        row = listing._index_to_line[listing.highlighted] - int(listing.scroll_y)
        assert 0 <= row <= height - 1 - screen.CONTEXT_LINES, f"cursor on row {row} of {height}: the next lines are cut off"
    drive(p, steps)
