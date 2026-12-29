"""Reading how loud a recording is, for the picture of it."""
import array
import asyncio
import math
import shutil
import wave

import pytest

from howl import waveform
from howl.waveform import RATE, Reader, buckets, decode


def recording(path, seconds=4, rate=8000):
    """Two silent seconds, then a tone."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array.array("h", [0 if i < rate * 2 else int(12000 * math.sin(i / 3)) for i in range(rate * seconds)]).tobytes())
    return path


def test_decode_ignores_a_cut_off_reading():
    raw = array.array("h", [1, -5, 300]).tobytes()
    assert decode(raw + b"\x01") == [1, 0, 300] and decode(b"") == []


def test_buckets_are_heights_between_0_and_1_whatever_the_length():
    for n in (1, 7, 90, 500):
        got = buckets([0] * 50 + [100] * 50, n)
        assert len(got) == n and all(0 <= h <= 1 for h in got)
    assert buckets([0] * 50 + [100] * 50, 10)[0] == 0 and buckets([0] * 50 + [100] * 50, 10)[-1] == 1


def test_a_quiet_recording_still_fills_the_height_and_silence_stays_flat():
    assert max(buckets([1, 2, 3, 2] * 20, 8)) == 1 and buckets([0] * 40, 8) == [0.0] * 8
    assert buckets([], 8) == [] and buckets([1], 0) == []


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_a_real_file_is_read(tmp_path):
    levels = asyncio.run(Reader().read(recording(tmp_path / "tone.wav")))
    assert abs(len(levels) - 4 * RATE) <= 2
    assert max(levels[:RATE]) < 50 < 2000 < min(levels[-RATE:-2])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_something_that_is_not_a_recording_has_no_picture(tmp_path):
    (tmp_path / "x.mp3").write_text("not sound")
    assert asyncio.run(Reader().read(tmp_path / "x.mp3")) == []


def test_without_ffmpeg_there_is_no_picture(monkeypatch, tmp_path):
    monkeypatch.setattr(waveform, "command", lambda src: ["no-such-program-anywhere"])
    assert asyncio.run(Reader().read(tmp_path / "x.wav")) == []
