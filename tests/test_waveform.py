"""Reading how loud a recording is, for the picture of it."""
import array
import asyncio
import gc
import math
import shutil
import sys
import time
import wave

import pytest

from howl import waveform
from howl.waveform import RATE, Reader, buckets, decode


def recording(path, seconds=4, rate=8000, right_only=False):
    """Two silent seconds, then a tone; in stereo with a silent left side if `right_only`."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2 if right_only else 1)
        w.setsampwidth(2)
        w.setframerate(rate)
        sound = [0 if i < rate * 2 else int(12000 * math.sin(i / 3)) for i in range(rate * seconds)]
        w.writeframes(array.array("h", [v for s in sound for v in ((0, s) if right_only else (s,))]).tobytes())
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
def test_every_channel_counts(tmp_path):
    levels = asyncio.run(Reader().read(recording(tmp_path / "right.wav", right_only=True)))
    assert max(levels[:RATE]) < 50 and min(levels[-RATE:-2]) > 1000


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_something_that_is_not_a_recording_has_no_picture(tmp_path):
    (tmp_path / "x.mp3").write_text("not sound")
    assert asyncio.run(Reader().read(tmp_path / "x.mp3")) == []


def test_without_ffmpeg_there_is_no_picture(monkeypatch, tmp_path):
    monkeypatch.setattr(waveform, "command", lambda src: ["no-such-program-anywhere"])
    assert asyncio.run(Reader().read(tmp_path / "x.wav")) == []


def test_quitting_halfway_stops_it_and_leaves_no_mess(monkeypatch, tmp_path, capfd):
    monkeypatch.setattr(waveform, "command", lambda src: [sys.executable, "-c", "import time; time.sleep(60)"])

    async def go(how):
        reader = Reader()
        task = asyncio.create_task(reader.read(tmp_path / "x.wav"))
        await asyncio.sleep(0.2)
        reader.stop() if how == "stop" else task.cancel()
        await asyncio.wait([task])
        return reader._proc
    for how in ("stop", "cancel"):
        began = time.monotonic()
        proc = asyncio.run(go(how))
        assert proc.wait(5) != 0 and time.monotonic() - began < 10
    gc.collect()
    assert "Traceback" not in capfd.readouterr().err
