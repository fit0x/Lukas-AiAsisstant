"""core/eleven_voice.py — the Live model thinks and listens; an ElevenLabs voice says the words.

Each reply's transcript is sent to ElevenLabs a sentence at a time. The model's
own audio is held back as the backup: if ElevenLabs cannot speak (no credit, bad
key, no connection) the held audio is played instead, so Lukas never goes mute.

Used only from the session's asyncio loop.
"""
from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path
from core import local_only

FLAG = Path(__file__).resolve().parent.parent.parent / "data" / "eleven_voice.on"
ENDS = re.compile(r"[.!?؟…。](?=\s|$)|\n")
SOFT = re.compile(r"[,;:،؛](?=\s)")
SHORTEST = 20            # characters: tiny pieces sound choppy and each one is a request
LONG = 110               # a long opening sentence is cut at a comma so he starts sooner
PIECE = 2400             # 50 ms of 24 kHz sound, so an interrupt is quick
FLASH = "eleven_flash_v2_5"


def settings() -> dict:
    from memory.config_manager import get_provider_config

    cfg = get_provider_config("elevenlabs")
    cfg.setdefault("model", FLASH)
    return cfg


def enabled() -> bool:
    return FLAG.exists() and not local_only.is_on()


def set_enabled(on: bool) -> None:
    if on:
        FLAG.parent.mkdir(parents=True, exist_ok=True)
        FLAG.write_text("on", encoding="utf-8")
    else:
        FLAG.unlink(missing_ok=True)


def split(text: str):
    """(whole sentences ready to be spoken, what is left)."""
    out, start = [], 0
    for m in ENDS.finditer(text):
        if m.end() - start >= SHORTEST:
            out.append(text[start:m.end()].strip())
            start = m.end()
    rest = text[start:]
    if not out and len(rest) > LONG:
        cuts = [m.end() for m in SOFT.finditer(rest) if m.end() >= SHORTEST]
        if cuts:
            out.append(rest[:cuts[-1]].strip())
            rest = rest[cuts[-1]:]
    return [s for s in out if s], rest


def _make():
    from providers.tts_elevenlabs import ElevenLabsTTS

    return ElevenLabsTTS(settings())


class _Turn:
    def __init__(self):
        self.said: asyncio.Queue = asyncio.Queue()
        self.text = ""
        self.held: list = []
        self.spoke = self.failed = self.direct = self.dead = False


class ElevenVoice:
    def __init__(self, emit, done, log=print, make=_make, clock=time.monotonic):
        self.emit, self.done, self.log, self.make, self.clock = emit, done, log, make, clock
        self.down_until = 0.0
        self._turn: _Turn | None = None          # the reply still arriving
        self._waiting: list = []                 # replies not finished being spoken
        self._task = None
        self._engine = None

    @property
    def busy(self) -> bool:
        return bool(self._waiting)

    def usable(self) -> bool:
        if not enabled() or self.clock() < self.down_until:
            return False
        cfg = settings()
        return bool(cfg.get("api_key") and cfg.get("voice_id"))

    def taking(self) -> bool:
        """True if this reply is ours: decided once, at its start."""
        return self._turn is not None or self.usable()

    def _current(self) -> _Turn:
        if self._turn is None:
            self._turn = _Turn()
            self._waiting.append(self._turn)
            if self._task is None or self._task.done():
                self._task = asyncio.get_running_loop().create_task(self._work())
        return self._turn

    def hold(self, pcm: bytes) -> None:
        turn = self._current()
        if turn.direct:
            self.emit(pcm)
        else:
            turn.held.append(pcm)

    def words(self, chunk: str) -> None:
        turn = self._current()
        turn.text = re.sub(r"\s+", " ", f"{turn.text} {chunk}").lstrip()
        ready, turn.text = split(turn.text)
        for sentence in ready:
            turn.said.put_nowait(sentence)

    def end(self) -> None:
        turn, self._turn = self._turn, None
        if turn is not None:
            if turn.text.strip():
                turn.said.put_nowait(turn.text.strip())
            turn.said.put_nowait(None)

    def cancel(self) -> None:
        """The user interrupted: drop everything not yet played."""
        for turn in self._waiting:
            turn.dead = True
        self._waiting, self._turn = [], None
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._engine = None

    def _fall_back(self, turn: _Turn) -> None:
        turn.direct = True
        for pcm in turn.held:
            self.emit(pcm)
        turn.held = []

    async def _say(self, turn: _Turn, sentence: str) -> None:
        if self._engine is None:
            self._engine = self.make()
        rest = b""
        async for part in self._engine.speak(sentence):
            if turn.dead:
                return
            rest += part
            while len(rest) >= PIECE:
                turn.spoke = True
                self.emit(rest[:PIECE])
                rest = rest[PIECE:]
        if len(rest) > 1 and not turn.dead:
            turn.spoke = True
            self.emit(rest[:len(rest) // 2 * 2])

    async def _work(self) -> None:
        while self._waiting:
            turn = self._waiting[0]
            while True:
                sentence = await turn.said.get()
                if sentence is None:
                    break
                if turn.failed or turn.direct:
                    continue
                try:
                    await self._say(turn, sentence)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    turn.failed, self._engine = True, None
                    # a refused key or spent allowance will not fix itself in a minute
                    hard = any(x in str(e).lower() for x in ("401", "402", "403", "429", "quota", "credit", "api key"))
                    self.down_until = self.clock() + (900 if hard else 60)
                    self.log(f"SYS: ElevenLabs could not speak ({str(e)[:120]}). Using the normal voice for now.")
                    if not turn.spoke:
                        self._fall_back(turn)
            if not turn.spoke and not turn.direct:
                self._fall_back(turn)                       # a reply with no words to send
            if turn in self._waiting:
                self._waiting.remove(turn)
        self.done()
