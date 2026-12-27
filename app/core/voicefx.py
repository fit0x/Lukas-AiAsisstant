"""core/voicefx.py — change how Lukas's voice sounds, on the audio as it arrives.

16-bit mono in, the same length out, so the mouth animation and the echo guard
keep their timing. State carries over between pieces, so there are no clicks.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

EFFECTS = ("none", "deep", "high", "robot", "echo", "radio")
STORE = Path(__file__).resolve().parent.parent.parent / "data" / "voice_effect.txt"
_current: str | None = None


def current() -> str:
    global _current
    if _current is None:
        try:
            saved = STORE.read_text(encoding="utf-8").strip()
        except OSError:
            saved = ""
        _current = saved if saved in EFFECTS else "none"
    return _current


def choose(effect: str) -> None:
    global _current
    if effect not in EFFECTS:
        raise ValueError(effect)
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(effect, encoding="utf-8")
    _current = effect


class VoiceFx:
    WINDOW = 1200                       # samples the pitch shifter works over (50 ms at 24 kHz)

    def __init__(self, rate: int = 24000):
        self.rate = rate
        self.reset()

    def reset(self) -> None:
        self._past = np.zeros(self.rate // 2, np.float32)   # input, or output for the echo
        self._count = 0
        self._last = ""

    def process(self, pcm: bytes, effect: str | None = None) -> bytes:
        effect = current() if effect is None else effect
        if effect == "none" or len(pcm) < 2:
            return pcm
        if effect != self._last:
            self.reset()
            self._last = effect
        x = np.frombuffer(pcm[:len(pcm) // 2 * 2], np.int16).astype(np.float32)
        y = getattr(self, "_" + effect)(x)
        self._count += len(x)
        return np.clip(y, -32768, 32767).astype(np.int16).tobytes()

    def _keep(self, x: np.ndarray) -> np.ndarray:
        """The samples before this piece followed by it; remembers the tail."""
        whole = np.concatenate((self._past, x))
        self._past = whole[-len(self._past):]
        return whole

    def _shift(self, x: np.ndarray, ratio: float) -> np.ndarray:
        """Pitch up or down without changing the speed: two taps sweeping a delay line, crossfaded."""
        whole = self._keep(x)
        start = len(whole) - len(x)
        n = np.arange(self._count, self._count + len(x), dtype=np.float64)
        w = self.WINDOW
        first = np.mod((1.0 - ratio) * n, w)
        out = np.zeros(len(x), np.float32)
        for delay in (first, np.mod(first + w / 2, w)):
            gain = np.sin(np.pi * delay / w) ** 2
            at = start + np.arange(len(x)) - delay - 1
            low = np.floor(at).astype(np.int64)
            part = (at - low).astype(np.float32)
            out += (whole[low] * (1 - part) + whole[low + 1] * part) * gain.astype(np.float32)
        return out

    def _deep(self, x):
        return self._shift(x, 0.8)

    def _high(self, x):
        return self._shift(x, 1.25)

    def _robot(self, x):
        n = np.arange(self._count, self._count + len(x))
        return x * (0.25 + 0.95 * np.sin(2 * np.pi * 60 * n / self.rate).astype(np.float32))

    def _echo(self, x):
        gap = int(self.rate * 0.17)
        history = self._past
        y = x.copy()
        for at in range(0, len(x), gap):
            piece = y[at:at + gap]
            piece += 0.4 * history[len(history) - gap:][:len(piece)]
            history = np.concatenate((history, piece))[-len(self._past):]
        self._past = history
        return y

    def _radio(self, x):
        taps = 101
        n = np.arange(taps) - taps // 2
        low = lambda hz: 2 * hz / self.rate * np.sinc(2 * hz / self.rate * n)
        kernel = ((low(3000) - low(500)) * np.hamming(taps)).astype(np.float32)
        whole = self._keep(x)[-(len(x) + taps - 1):]
        return np.convolve(whole, kernel, mode="valid") * 1.6
