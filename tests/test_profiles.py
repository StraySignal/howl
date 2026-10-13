"""Export profiles: loading, validation, and the example file."""
import pytest

from howl.cli import main
from howl.profiles import ProfileError, get_profile, init_example, load_profiles, profiles_path


def write(tmp_path, body):
    p = tmp_path / "profiles.toml"
    p.write_text(body)
    return p


def test_example_profile_loads_with_sensible_values(tmp_path):
    path = init_example(tmp_path / "p.toml")
    p = load_profiles(path)["meetings"]
    assert p.mode == "auto" and p.placement == "end" and p.heading == "Notes" and p.audio_format == "m4a"
    assert p.audio_bitrate == "48k" and p.callout and p.callout_collapsed and p.markers
    assert p.line_format == "{speaker} **{time}** {text}"
    assert str(p.template_file()).endswith("999 - Resources/templates/Meeting Template.md")
    assert not str(p.root).startswith("~")                              # ~ expanded


def test_init_never_overwrites_content_but_fills_a_blank_file(tmp_path):
    path = init_example(tmp_path / "p.toml")
    with pytest.raises(ProfileError, match="already exists"):
        init_example(path)
    blank = tmp_path / "blank.toml"
    blank.write_text("\n  \n")
    init_example(blank)
    assert "meetings" in load_profiles(blank)


def test_defaults_path_uses_xdg_config_home(tmp_path):
    assert profiles_path().name == "profiles.toml" and "howl" in profiles_path().parts
    assert load_profiles() == {}                                         # nothing there yet, not an error


@pytest.mark.parametrize("body, message", [
    ('[profiles.x]\nnote_path = "a.md"\n', "'root' is required"),
    ('[profiles.x]\nroot = "/v"\nmode = "sideways"\n', "mode must be one of"),
    ('[profiles.x]\nroot = "/v"\nplacement = "middle"\n', "placement must be one of"),
    ('[profiles.x]\nroot = "/v"\naudio_format = "wav"\n', "audio_format must be one of"),
    ('[profiles.x]\nroot = "/v"\nnote_path = "{nope}/{title}.md"\n', "bad note_path"),
    ('[profiles.x]\nroot = "/v"\nline_format = "{speaker} {when}"\n', "bad line_format"),
    ('[profiles.x]\nroot = "/v"\nnote_path = "{title}.txt"\n', "should end in .md"),
    ('[profiles.x]\nroot = "/v"\ncolour = "red"\n', "unknown setting"),
    ("[profiles.x\n", "not valid TOML"),
])
def test_invalid_profiles_give_clear_errors(tmp_path, body, message):
    with pytest.raises(ProfileError, match=message):
        load_profiles(write(tmp_path, body))


def test_get_profile_lists_what_exists(tmp_path):
    path = write(tmp_path, '[profiles.a]\nroot = "/v"\n[profiles.b]\nroot = "/v"\n')
    assert get_profile("a", path).name == "a"
    with pytest.raises(ProfileError, match="have: a, b"):
        get_profile("c", path)


def test_cli_profile_commands(capsys):
    assert main(["profile"]) == 0
    assert "no profiles yet" in capsys.readouterr().out
    assert main(["profile", "init"]) == 0
    assert main(["profile", "list"]) == 0 and "meetings  (auto" in capsys.readouterr().out
    assert main(["profile", "show", "meetings"]) == 0 and "placement = end" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="already exists"):
        main(["profile", "init"])
    with pytest.raises(SystemExit, match="no profile 'zzz'"):
        main(["profile", "show", "zzz"])
