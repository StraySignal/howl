"""How far a transcription has got, worked out from the lines `howl transcribe` prints. No UI code.

Only what the program really reports: which of the seven steps it is on, how much of the recording has been heard, and
the percentage of the two slow speaker steps. There is no overall percentage, because the steps take unpredictable time.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

STEPS = ["load", "transcribe", "load", "speech", "count", "voices", "turns"]
LOAD, HEAR, LOAD_VOICES, SPEECH, COUNT, VOICES, TURNS = range(7)
DOING = ["loading the model", "transcribing", "loading the speaker model", "finding speech", "counting speakers",
         "fingerprinting voices", "assigning turns"]

_HEARD = re.compile(r"\s*transcribed to (\d+)s / (\d+)s")
_LENGTH = re.compile(r"transcribing \(.*duration=(\d+)s\)")
_VOICE = re.compile(r"\s*diarizing: (.+?) (?:(\d+)%|done)$")
_VOICE_STEP = {"finding speech": SPEECH, "counting speakers": COUNT, "fingerprinting voices": VOICES, "assigning turns": TURNS}


@dataclass
class Progress:
    step: int = LOAD
    heard: int = 0                  # seconds of the recording transcribed so far
    length: int = 0                 # seconds in the whole recording, 0 until it is known
    percent: int | None = None      # of the current speaker step, when it reports one

    def feed(self, line: str) -> None:
        if m := _HEARD.match(line):
            self.step, self.heard, self.length = HEAR, int(m[1]), int(m[2])
        elif m := _LENGTH.match(line):
            self.step, self.heard, self.length = HEAR, 0, int(m[1])
        elif line.startswith("GPU transcription failed"):       # it starts again from the beginning on the CPU
            self.step, self.heard, self.percent = LOAD, 0, None
        elif line.startswith("loading diarization"):
            self.step, self.percent = LOAD_VOICES, None
        elif line.startswith("found ") and " of speech in " in line:
            self.step = HEAR
        elif line.startswith(("diarizing", "GPU diarization failed")):
            self.step, self.percent = SPEECH, None
        elif (m := _VOICE.match(line)) and m[1] in _VOICE_STEP:
            step, percent = _VOICE_STEP[m[1]], int(m[2]) if m[2] else 100
            if percent >= 100 and step < TURNS:
                step, percent = step + 1, None                  # finished: the next one is what's running now
            if step >= self.step:                               # a late "done" for a step already passed changes nothing
                self.step, self.percent = step, percent if step in (SPEECH, VOICES) else None

    @property
    def fraction(self) -> float:
        """How much of the recording has been heard, 0 to 1."""
        if self.step > HEAR:
            return 1.0
        return min(1.0, self.heard / self.length) if self.length else 0.0
