"""core/wakeword.py — optional "Hey Lukas": nothing from the microphone is sent until the name is heard.

Off unless the user turns it on. While waiting, short bursts of speech are
transcribed on this PC by a small Whisper model and thrown away. Once the name
is heard the microphone works as usual, until it has been quiet for a while.
"""
from __future__ import annotations

import queue
import re
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
FLAG = ROOT / "data" / "wake_word.on"
MODEL_DIR = ROOT / "data" / "whisper-tiny"
RATE = 16000
AWAKE_FOR = 45.0                 # seconds of quiet before he waits for the name again
# What a small model really writes for "Hey Lukas" and "يا لوكاس".
NAME = re.compile(r"^\W*(?:(?:hey|hej|hei|hay|hi|hello|ok|okay|yo|a|هاي|هي|مرحبا|اهلا|أهلا|يا)\W+)?(?:يا\s*)?"
                  r"(?:lukas|lucas|luka|luca|lukaz|loukas|lookas|lukus|lucus|lucky's|lucas's|ل[وُ]?[كقغجخ]ا?[سصز]|لوكا)\b", re.I)


def heard_name(text: str) -> bool:
    return bool(NAME.search(text.strip()))


class WakeGate:
    def __init__(self, on_wake=None, on_sleep=None, send=None, transcribe=None, clock=time.monotonic):
        self.on_wake, self.on_sleep = on_wake, on_sleep
        self.send = send                        # (bytes) -> None: hand over what was said with the name
        self.clock = clock
        self.enabled = FLAG.exists()
        self._awake_until = 0.0
        self._was_awake = False
        self._floor = 200.0
        self._before: deque = deque(maxlen=6)    # a little sound from before speech starts
        self._speech: list = []
        self._quiet = 0.0
        self._jobs: queue.Queue = queue.Queue(maxsize=2)
        self._transcribe = transcribe or self._whisper
        self._model = None
        self._worker = None

    def set_enabled(self, on: bool) -> None:
        self.enabled = on
        FLAG.parent.mkdir(parents=True, exist_ok=True)
        if on:
            FLAG.write_text("on", encoding="utf-8")
        else:
            FLAG.unlink(missing_ok=True)
        self._awake_until = 0.0
        self._speech = []

    def awake(self) -> bool:
        return not self.enabled or self.clock() < self._awake_until

    def touch(self) -> None:
        """Lukas is speaking or being spoken to: the quiet time starts over."""
        if self.enabled and self.clock() < self._awake_until:
            self._awake_until = self.clock() + AWAKE_FOR

    def allow(self, block: np.ndarray) -> bool:
        """Called for every piece of microphone audio. True: send it on."""
        if not self.enabled:
            return True
        samples = np.asarray(block, np.int16).ravel()
        level = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))) if len(samples) else 0.0
        loud = level > max(350.0, self._floor * 3.0)
        if not loud:
            self._floor = 0.98 * self._floor + 0.02 * level
        if self.clock() < self._awake_until:
            self._was_awake = True
            if loud:
                self._awake_until = self.clock() + AWAKE_FOR
            return True
        if self._was_awake:
            self._was_awake = False
            if self.on_sleep:
                self.on_sleep()
        length = len(samples) / RATE
        if loud or self._speech:
            if not self._speech:
                self._speech = list(self._before)
            self._speech.append(samples.copy())
            self._quiet = 0.0 if loud else self._quiet + length
            total = sum(len(s) for s in self._speech) / RATE
            if self._quiet >= 0.5 or total >= 4.0:
                said, self._speech = self._speech, []
                if total - self._quiet >= 0.3:
                    self._queue(np.concatenate(said))
        else:
            self._before.append(samples.copy())
        return False

    def _queue(self, audio: np.ndarray) -> None:
        if self._worker is None:
            self._worker = threading.Thread(target=self._work, daemon=True, name="wake-word")
            self._worker.start()
        try:
            self._jobs.put_nowait(audio)
        except queue.Full:
            pass

    def _work(self) -> None:
        while True:
            self.check(self._jobs.get())

    def check(self, audio: np.ndarray) -> bool:
        try:
            text = self._transcribe(audio)
        except Exception as e:
            print(f"[Wake] could not listen: {type(e).__name__}: {e}")
            return False
        if not self.enabled or not heard_name(text):
            return False
        self._awake_until = self.clock() + AWAKE_FOR
        if self.on_wake:
            self.on_wake()
        if self.send:                           # "Hey Lukas, what time is it" in one breath
            self.send(audio.tobytes())
        return True

    def _whisper(self, audio: np.ndarray) -> str:
        if self._model is None:
            from faster_whisper import WhisperModel
            self._model = WhisperModel("tiny", device="cpu", compute_type="int8", download_root=str(MODEL_DIR),
                                       local_files_only=True)
        # No hint with his name in it: measured, the model then left the name out, as if already said.
        parts, _ = self._model.transcribe(audio.astype(np.float32) / 32768.0, beam_size=1,
                                          condition_on_previous_text=False)
        return " ".join(p.text for p in parts)


_gate: WakeGate | None = None


def gate() -> WakeGate:
    global _gate
    if _gate is None:
        _gate = WakeGate()
    return _gate
