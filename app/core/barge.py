"""
core/barge.py - hearing the user while Lukas is talking.

On speakers the microphone hears Lukas too. This learns, tone by tone, how Lukas's voice arrives back in this room: how
loud, how late, and how it lingers. It then predicts the echo a moment ahead and listens only for what the prediction
does not explain. It works on loudness per tone and not on the exact wave, so small timing errors do no harm.
"""
from __future__ import annotations

import collections, threading, time

import numpy as np

RATE, HOP, WIN = 16000, 256, 512                # 16 ms steps
LAGS = 44                                       # echo may arrive up to 0.7 s late
EDGES = np.geomspace(180, 7200, 25)
_FREQ = np.fft.rfftfreq(WIN, 1 / RATE)
_BANDS = np.stack([((_FREQ >= a) & (_FREQ < b)).astype(np.float32) for a, b in zip(EDGES[:-1], EDGES[1:])])
_BANDS[_BANDS.sum(1) == 0, 0] = 0
_WINDOW = np.hanning(WIN).astype(np.float32)
COUNT = len(_BANDS)


def bands(x):
    """Loudness per tone for every 16 ms of sound (float samples at 16 kHz, with WIN-HOP samples of lead-in)."""
    n = (len(x) - WIN) // HOP + 1
    if n <= 0:
        return np.zeros((0, COUNT), np.float32)
    f = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP][:n] * _WINDOW
    return np.sqrt((np.abs(np.fft.rfft(f, axis=1)) ** 2) @ _BANDS.T + 1e-9).astype(np.float32)


class BargeIn:
    KEEP = 16                                   # blocks of 64 ms kept, about 1 s

    def __init__(self):
        self.gain = np.zeros((LAGS, COUNT), np.float32)
        self.noise = None                       # the room's hiss, taken from the quietest moments
        self.recent, self.count = collections.deque(maxlen=160), 0
        self.learned = 0                        # steps of echo studied so far
        self.echoing = 2.0                      # how far the echo stands above the hiss; assume speakers at first
        self.margin, self.held = 1.5, np.zeros(COUNT, np.float32)
        self.usual = 0.10                       # how much of the echo normally stays unexplained here
        self.ref = {}                           # 16 ms slot -> loudness per tone that is being played
        self.tail_out = np.zeros(WIN - HOP, np.float32)
        self.tail_mic = np.zeros(WIN - HOP, np.float32)
        self.next_slot = None
        self.scores = collections.deque(maxlen=20)
        self.before = collections.deque(maxlen=self.KEEP)
        self.lock = threading.Lock()

    # -- what is being played ---------------------------------------------------

    def playing(self, pcm, rate, at):
        """`at` is the clock time this piece will be heard."""
        x = np.asarray(pcm, np.float32).reshape(-1) / 32768
        if rate != RATE:
            n = int(len(x) * RATE / rate)
            x = np.interp(np.arange(n) * rate / RATE, np.arange(len(x)), x).astype(np.float32)
        with self.lock:
            slot = round(at * RATE / HOP)
            if self.next_slot is not None and abs(slot - self.next_slot) <= 3:
                slot = self.next_slot           # one continuous sentence
            else:
                self.tail_out[:] = 0
            rows = bands(np.concatenate([self.tail_out, x]))
            for i, row in enumerate(rows):
                self.ref[slot + i] = row
            used = len(rows) * HOP
            self.tail_out = np.concatenate([self.tail_out, x])[used:][:WIN - 1]
            self.next_slot = slot + len(rows)
            old = slot - LAGS * 3
            for k in [k for k in self.ref if k < old]:
                del self.ref[k]

    # -- what the microphone hears ------------------------------------------------

    def reset(self):
        self.scores.clear()
        self.before.clear()

    def hear(self, block, now=None):
        """One microphone block while Lukas talks. True once someone is really speaking over it."""
        self.before.append(np.array(block, copy=True))
        x = np.asarray(block, np.float32).reshape(-1) / 32768
        start = (time.time() if now is None else now) - len(x) / RATE
        rows = bands(np.concatenate([self.tail_mic, x]))
        self.tail_mic = np.concatenate([self.tail_mic, x])[-(WIN - HOP):]
        first = round(start * RATE / HOP)
        with self.lock:
            for i, mic in enumerate(rows):
                self._step(first + i, mic)
        return self._decide()

    def _step(self, slot, mic):
        self.recent.append(mic)
        self.count += 1
        if self.noise is None or self.count % 8 == 0:
            self.noise = np.percentile(np.stack(self.recent), 12, axis=0).astype(np.float32) * 1.25 + 0.004
        zero = np.zeros(COUNT, np.float32)
        around = np.stack([self.ref.get(slot - k, zero) for k in range(-2, LAGS + 2)])
        past = around[2:-2]
        echo = (self.gain * past).sum(0)
        # Clocks slip a little and rooms smear sound, so the loudest echo expected within 32 ms either way counts.
        wide = np.maximum.reduce([(self.gain * around[2 + d:LAGS + 2 + d]).sum(0) for d in (-2, -1, 1, 2)] + [echo])
        self.held = np.maximum(wide, self.held * 0.82)
        over = np.maximum(mic - self.margin * self.held - 2.5 * self.noise, 0)
        total = float(mic.sum())
        if past.any():
            self.echoing += 0.01 * (float(echo.sum()) / float(self.noise.sum()) - self.echoing)
        loud = total > 3.0 * float(self.noise.sum())
        score = float(over.sum()) / total if loud else 0.0
        self.scores.append(score)
        playing = float(past.sum()) > 0.5
        # Study the echo: always at first, later only from moments that hold nobody else.
        if playing and (self.learned < 150 or score < self.limit):
            step = 0.5 if self.learned < 150 else 0.12
            wrong = mic - echo
            wrong = np.where(wrong > 0, wrong, wrong * 0.6)     # better to expect a little too much echo than too little
            self.gain = np.maximum(self.gain + step * past * wrong / ((past ** 2).sum(0) + 0.05), 0)
            self.learned += 1
            if loud and self.learned > 60 and float(echo.sum()) > 0.25 * total:
                self.usual += (0.06 if score > self.usual else 0.01) * (score - self.usual)

    @property
    def limit(self):
        return min(0.5, max(0.22, self.usual * 2.0 + 0.12))

    def _decide(self):
        if len(self.scores) < 16 or self.count < 40:
            return False
        if self.learned < 90 and any(self.gain.ravel() > 0.02):
            return False                        # an echo exists here but is not known well enough yet
        s = np.array(self.scores)
        need = 13 if self.echoing > 1.0 else 9          # with headphones there is nothing to confuse it with
        return bool((s > self.limit).sum() >= need and s.mean() > self.limit)      # within the last 0.32 s

    def mistake(self):
        """It stopped, but nobody had spoken: be harder to interrupt from now on."""
        self.margin = min(3.5, self.margin * 1.25)

    def right(self):
        self.margin = max(1.5, self.margin * 0.97)

    def words(self):
        """The sound from just before the interruption, so that nothing said is lost."""
        out = list(self.before)
        self.reset()
        return out
