"""Sentence splitting, section building, and legacy-result upgrade."""
from howl.pipeline import merge
from howl.transcript import split_all, split_text, split_words, upgrade_result


def words(text, step=0.5, t0=0.0):
    out, t = [], t0
    for tok in text.split():
        out.append({"start": t, "end": t + step, "word": " " + tok})
        t += step
    return out


def texts(sentences):
    return ["".join(w["word"] for w in s).strip() for s in sentences]


def test_split_words_on_terminators():
    got = texts(split_words(words("Hello there. How are you? I'm fine! Thanks")))
    assert got == ["Hello there.", "How are you?", "I'm fine!", "Thanks"]


def test_abbreviations_and_lowercase_runon_do_not_split():
    assert texts(split_words(words("Dr. Smith called. He left"))) == ["Dr. Smith called.", "He left"]
    # lowercase after a period is a run-on, not a new sentence
    assert texts(split_words(words("Yeah. and then we went"))) == ["Yeah. and then we went"]
    # but a question mark always ends one
    assert texts(split_words(words("Really? and then"))) == ["Really?", "and then"]


def test_split_text_matches_word_rules():
    assert split_text("Hi there. How are you? Fine.") == ["Hi there.", "How are you?", "Fine."]
    assert split_text("See Dr. Smith. He knows") == ["See Dr. Smith.", "He knows"]
    assert split_text("no punctuation here") == ["no punctuation here"]
    assert split_text("") == [""]


def test_merge_makes_sentence_sections_with_parts():
    w = words("Hi. How are you?", t0=0) + words("Good, thanks. You?", t0=4)
    turns = [{"start": 0, "end": 3.5, "speaker": "A"}, {"start": 3.9, "end": 8, "speaker": "B"}]
    secs = merge(w, turns)
    assert [(s["speaker"], s["text"]) for s in secs] == [
        ("A", "Hi."), ("A", "How are you?"), ("B", "Good, thanks."), ("B", "You?")]
    for s in secs:
        assert len(s["parts"]) == 1 and s["parts"][0]["text"] == s["text"]
        assert s["start"] == s["parts"][0]["start"] and s["end"] == s["parts"][-1]["end"]


def test_merge_splits_runs_on_long_pause():
    w = words("one two", t0=0) + words("three four", t0=10)
    secs = merge(w, [{"start": 0, "end": 20, "speaker": "A"}])
    assert [s["text"] for s in secs] == ["one two", "three four"]


def test_upgrade_legacy_result_estimates_part_times():
    r = {"utterances": [{"start": 10.0, "end": 20.0, "speaker": "A", "text": "Short one. A much longer second sentence."}]}
    assert upgrade_result(r) is True
    p = r["utterances"][0]["parts"]
    assert [x["text"] for x in p] == ["Short one.", "A much longer second sentence."]
    assert p[0]["start"] == 10.0 and abs(p[-1]["end"] - 20.0) < 0.01
    assert abs(p[0]["end"] - p[1]["start"]) < 0.01 and p[0]["end"] < p[1]["end"]
    assert upgrade_result(r) is False  # idempotent


def test_split_all_makes_one_section_per_sentence():
    r = {"utterances": [{"start": 0, "end": 4, "speaker": "A", "text": "One. Two."}]}
    upgrade_result(r)
    split_all(r)
    assert [(u["speaker"], u["text"]) for u in r["utterances"]] == [("A", "One."), ("A", "Two.")]
    assert all(len(u["parts"]) == 1 for u in r["utterances"])
