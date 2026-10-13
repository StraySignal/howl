"""Saving and deleting profiles without disturbing the rest of a hand-edited file."""
import pytest

from howl.profiles import ProfileError, defaults, delete_profile, load_profiles, raw_profile, save_profile

HAND_EDITED = '''# my export profiles - keep these notes!
[profiles.meetings]
root = "~/Obsidian/Work"                       # my vault
note_path = "980 - Meetings/{yyyy}/{yyyy}-{mm}/{date} - {title}.md"
heading = "Notes"        # always under Notes
audio_bitrate = "48k"

[profiles.other]
root = "/tmp/other"
'''


@pytest.fixture
def cfg(tmp_path):
    p = tmp_path / "profiles.toml"
    p.write_text(HAND_EDITED)
    return p


def test_changing_one_setting_leaves_comments_and_the_other_profile_alone(cfg):
    values = {**raw_profile("meetings", cfg), "placement": "start"}
    save_profile("meetings", values, cfg)
    text = cfg.read_text()
    assert "# my export profiles - keep these notes!" in text and "# my vault" in text and "# always under Notes" in text
    assert 'root = "~/Obsidian/Work"' in text                       # ~ not expanded into an absolute path
    assert 'placement = "start"' in text and "[profiles.other]" in text
    assert load_profiles(cfg)["meetings"].placement == "start" and load_profiles(cfg)["other"].root.as_posix() == "/tmp/other"
    assert cfg.with_name("profiles.toml.bak").read_text() == HAND_EDITED     # one-step safety copy


def test_unchanged_values_are_not_rewritten(cfg):
    save_profile("meetings", {**defaults(), **raw_profile("meetings", cfg)}, cfg)   # everything explicit, nothing changed
    assert cfg.read_text() == HAND_EDITED


def test_new_profile_writes_only_non_defaults(cfg):
    save_profile("meetings2", {**defaults(), "root": "~/V", "note_path": "Notes/{date} - {title}.md", "audio": False}, cfg)
    block = cfg.read_text().split("[profiles.meetings2]")[1]
    assert 'root = "~/V"' in block and 'note_path = "Notes/{date} - {title}.md"' in block and "audio = false" in block
    assert "placement" not in block and "line_format" not in block and "callout" not in block
    assert load_profiles(cfg)["meetings2"].audio is False


def test_blanked_optional_settings_are_removed(cfg):
    save_profile("meetings", {**raw_profile("meetings", cfg), "heading": ""}, cfg)
    assert "heading" not in raw_profile("meetings", cfg) and load_profiles(cfg)["meetings"].heading is None


def test_invalid_values_are_refused_and_nothing_is_written(cfg):
    with pytest.raises(ProfileError, match="mode must be one of"):
        save_profile("meetings", {**raw_profile("meetings", cfg), "mode": "sideways"}, cfg)
    with pytest.raises(ProfileError, match="needs a name"):
        save_profile("  ", {"root": "/v"}, cfg)
    with pytest.raises(ProfileError, match="'root' is required"):
        save_profile("x", {"note_path": "{title}.md"}, cfg)
    assert cfg.read_text() == HAND_EDITED and not cfg.with_name("profiles.toml.bak").exists()


def test_creates_the_file_and_handles_names_with_spaces(tmp_path):
    p = tmp_path / "new" / "profiles.toml"
    save_profile("Client Calls", {"root": "/v"}, p)
    assert list(load_profiles(p)) == ["Client Calls"]


def test_delete_profile(cfg):
    assert delete_profile("other", cfg) and list(load_profiles(cfg)) == ["meetings"]
    assert "# my export profiles" in cfg.read_text() and delete_profile("other", cfg) is False
    assert delete_profile("x", cfg.parent / "missing.toml") is False


def test_unknown_settings_are_reported_and_only_removed_when_asked(tmp_path):
    from howl.profiles import unknown_settings
    p = tmp_path / "profiles.toml"
    p.write_text('[profiles.x]\nroot = "/v"\ncolour = "red"\nmode = "sideways"\n')
    assert unknown_settings("x", p) == ["colour"] and unknown_settings("nope", p) == []
    save_profile("x", {"root": "/v", "mode": "auto"}, p)                 # an ordinary save leaves them alone
    assert "colour" in p.read_text()
    save_profile("x", {"root": "/v", "mode": "auto"}, p, prune_unknown=True)
    text = p.read_text()
    assert "colour" not in text and 'mode = "auto"' in text and load_profiles(p)["x"].mode == "auto"


def test_the_lenient_loader_reports_each_problem_without_hiding_the_good_profiles(tmp_path):
    from howl.profiles import load_profiles_lenient
    p = tmp_path / "profiles.toml"
    p.write_text('[profiles.good]\nroot = "/v"\n[profiles.badmode]\nroot = "/v"\nmode = "sideways"\n[profiles.noroot]\nnote_path = "a.md"\n[profiles.typo]\nroot = "/v"\ncolour = 1\n')
    good, bad = load_profiles_lenient(p)
    assert list(good) == ["good"] and sorted(bad) == ["badmode", "noroot", "typo"]
    assert "mode must be one of" in bad["badmode"] and "'root' is required" in bad["noroot"] and "unknown setting" in bad["typo"]
    assert load_profiles_lenient(tmp_path / "missing.toml") == ({}, {})
    p.write_text("[profiles.x\n")
    with pytest.raises(ProfileError, match="not valid TOML"):
        load_profiles_lenient(p)


def test_a_file_that_is_not_toml_gives_a_clear_error_when_saving_or_deleting(tmp_path):
    p = tmp_path / "profiles.toml"
    p.write_text("[profiles.x\n")
    with pytest.raises(ProfileError, match="isn't valid TOML"):
        save_profile("y", {"root": "/v"}, p)
    with pytest.raises(ProfileError, match="isn't valid TOML"):
        delete_profile("x", p)
    assert p.read_text() == "[profiles.x\n"
