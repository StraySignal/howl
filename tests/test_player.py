"""Player, using a fake ffplay script so no audio hardware is needed."""
import stat
import time

from howl.player import Player


def fake_ffplay(tmp_path, sleep="0.05"):
    """An executable that logs its arguments, sleeps, and exits."""
    log = tmp_path / "calls.log"
    script = tmp_path / "ffplay"
    script.write_text(f'#!/bin/sh\necho "$@" >> {log}\nsleep {sleep}\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script), log


def wait_until(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_plays_clips_in_order_with_seek_and_duration(tmp_path):
    binary, log = fake_ffplay(tmp_path)
    events = []
    p = Player(binary, on_change=events.append)
    p.play(tmp_path / "m.mp4", [(1.5, 2.0), (10.0, 3.25)])
    assert wait_until(lambda: events == [True, False])
    calls = log.read_text().splitlines()
    assert len(calls) == 2
    assert "-ss 1.50 -t 2.00" in calls[0] and "-ss 10.00 -t 3.25" in calls[1]
    assert "-nodisp" in calls[0] and "-autoexit" in calls[0] and calls[0].endswith("m.mp4")
    assert not p.playing


def test_stop_interrupts_and_skips_remaining_clips(tmp_path):
    binary, log = fake_ffplay(tmp_path, sleep="30")
    events = []
    p = Player(binary, on_change=events.append)
    p.play(tmp_path / "m.mp4", [(0, 5), (6, 5), (12, 5)])
    assert wait_until(lambda: log.exists())
    t0 = time.time()
    p.stop()
    assert time.time() - t0 < 3 and not p.playing
    assert len(log.read_text().splitlines()) == 1      # later clips never started
    assert events == [True]                            # a stopped run doesn't report "finished"


def test_new_play_replaces_the_old_one(tmp_path):
    binary, log = fake_ffplay(tmp_path, sleep="30")
    p = Player(binary)
    p.play(tmp_path / "a.mp4", [(0, 5)])
    assert wait_until(lambda: log.exists())
    p.play(tmp_path / "b.mp4", [(1, 2)])
    assert wait_until(lambda: len(log.read_text().splitlines()) == 2)
    p.stop()
    assert "a.mp4" in log.read_text().splitlines()[0] and "b.mp4" in log.read_text().splitlines()[1]


def test_unavailable_binary_is_reported_not_raised(tmp_path):
    p = Player("definitely-not-a-real-player")
    assert not p.available
    p.play(tmp_path / "m.mp4", [(0, 1)])  # must not raise
    p.stop()


def test_clips_are_cut_with_ffmpeg_before_playing(tmp_path):
    import shutil
    import subprocess
    if shutil.which("ffmpeg") is None:
        import pytest
        pytest.skip("ffmpeg not installed")
    media = tmp_path / "tone.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
                    str(media)], check=True)
    played = tmp_path / "played"
    played.mkdir()
    script = tmp_path / "ffplay"       # copies the file it was asked to play, so we can inspect it
    script.write_text(f'#!/bin/sh\nfor last; do :; done\ncp "$last" {played}/clip_$$.wav\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    events = []
    Player(str(script), on_change=events.append).play(media, [(2.0, 1.5)])
    assert wait_until(lambda: events == [True, False])
    clip, = played.glob("clip_*.wav")
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(clip)], capture_output=True, text=True).stdout)
    assert abs(dur - 1.5) < 0.1
