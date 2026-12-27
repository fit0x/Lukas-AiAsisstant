"""The ElevenLabs voice: order, backup, interrupting, and the key box. No network."""
import asyncio
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from core import eleven_voice  # noqa: E402

GOOGLE = b"g" * 4800


class Fake:
    def __init__(self, fail=None, slow=0.0):
        self.heard, self.fail, self.slow = [], fail, slow

    async def speak(self, text):
        self.heard.append(text)
        if self.fail:
            raise RuntimeError(self.fail)
        await asyncio.sleep(self.slow)
        yield b"e" * 5000


def run(tmp_path, monkeypatch, engine, script):
    monkeypatch.setattr(eleven_voice, "FLAG", tmp_path / "on")
    monkeypatch.setattr(eleven_voice, "settings", lambda: {"api_key": "k", "voice_id": "v"})
    eleven_voice.set_enabled(True)
    played, finished, lines = [], [], []

    async def main():
        voice = eleven_voice.ElevenVoice(played.append, lambda: finished.append(1), log=lines.append, make=lambda: engine)
        await script(voice)
        for _ in range(100):
            if not voice.busy:
                break
            await asyncio.sleep(0.01)
        return voice

    voice = asyncio.run(main())
    return voice, b"".join(played), finished, lines


def test_speaks_sentence_by_sentence_and_drops_the_model_audio(tmp_path, monkeypatch):
    engine = Fake()

    async def script(v):
        v.hold(GOOGLE)
        for piece in ("Okay so the first thing", "is your browser.", "Then check the", "download folder, yeah?"):
            v.words(piece)
        v.end()

    voice, sound, finished, _ = run(tmp_path, monkeypatch, engine, script)
    assert engine.heard == ["Okay so the first thing is your browser.", "Then check the download folder, yeah?"]
    assert sound == b"e" * 10000 and finished == [1] and not voice.busy


@pytest.mark.parametrize("error,wait", [("401 invalid api key", 900), ("quota_exceeded", 900), ("connection reset", 60)])
def test_the_model_voice_takes_over_when_it_cannot_speak(tmp_path, monkeypatch, error, wait):
    async def script(v):
        v.hold(GOOGLE)
        v.words("Here is a whole sentence for you.")
        await asyncio.sleep(0.05)
        v.hold(GOOGLE)                                  # still arriving after the failure
        v.end()

    voice, sound, finished, lines = run(tmp_path, monkeypatch, Fake(fail=error), script)
    assert sound == GOOGLE + GOOGLE and finished == [1] and "normal voice" in lines[0]
    assert voice.down_until - voice.clock() == pytest.approx(wait, abs=2) and not voice.usable()


def test_a_reply_without_words_is_still_heard(tmp_path, monkeypatch):
    async def script(v):
        v.hold(GOOGLE)
        v.end()

    assert run(tmp_path, monkeypatch, Fake(), script)[1] == GOOGLE


def test_interrupting_stops_it(tmp_path, monkeypatch):
    engine = Fake(slow=0.3)

    async def script(v):
        v.words("This is a long first sentence to say. And this is the second one here.")
        await asyncio.sleep(0.05)
        v.cancel()
        await asyncio.sleep(0.4)

    voice, sound, _, _ = run(tmp_path, monkeypatch, engine, script)
    assert sound == b"" and len(engine.heard) == 1 and not voice.busy


def test_it_is_off_unless_set_up(tmp_path, monkeypatch):
    monkeypatch.setattr(eleven_voice, "FLAG", tmp_path / "on")
    monkeypatch.setattr(eleven_voice, "settings", lambda: {"api_key": "k", "voice_id": "v"})
    voice = eleven_voice.ElevenVoice(lambda b: None, lambda: None)
    assert not voice.taking()
    eleven_voice.set_enabled(True)
    monkeypatch.setattr(eleven_voice, "settings", lambda: {})
    assert not voice.taking()


def test_sentences_are_cut_sensibly():
    assert eleven_voice.split("Yes. That works fine for me. And") == (["Yes. That works fine for me."], " And")
    assert eleven_voice.split("تمام، هعمل ده دلوقتي حالا. طيب")[0] == ["تمام، هعمل ده دلوقتي حالا."]
    long = "so the thing you want to look at first is the settings page on the left side, and after that the other one that sits under it"
    assert eleven_voice.split(long)[0] == ["so the thing you want to look at first is the settings page on the left side,"]


def test_the_key_box_hides_the_key_and_saves_the_choice(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication, QLineEdit

    app = QApplication.instance() or QApplication([sys.argv[0]])
    from gui.eleven_dialog import ElevenDialog
    monkeypatch.setattr(eleven_voice, "FLAG", tmp_path / "on")
    monkeypatch.setattr(eleven_voice, "settings", lambda: {})
    saved = []
    box = ElevenDialog(engine=lambda key: type("E", (), {"voices": lambda s: [("id1", "Rachel"), ("id2", "Adam")]})(),
                       save=lambda who, values: saved.append((who, values)))
    assert box.key.echoMode() == QLineEdit.EchoMode.Password
    box.use()
    assert not saved and not eleven_voice.enabled()
    box.key.setText("sk-test")
    box.load()
    for _ in range(200):
        app.processEvents()
        if box.voices.count() == 2:
            break
    box.voices.setCurrentIndex(1)
    box.use()
    assert saved == [("elevenlabs", {"api_key": "sk-test", "voice_id": "id2", "voice_name": "Adam"})] and eleven_voice.enabled()


def test_lukas_reply_loop_uses_the_voice(tmp_path, monkeypatch):
    """The real JarvisLive._receive_audio, fed a made-up reply."""
    import types
    from unittest.mock import MagicMock

    import main

    monkeypatch.setattr(eleven_voice, "FLAG", tmp_path / "on")
    monkeypatch.setattr(eleven_voice, "settings", lambda: {"api_key": "k", "voice_id": "v"})
    engine = Fake(slow=0.05)

    def reply(data=None, **content):
        fields = dict(output_transcription=None, input_transcription=None, interrupted=None, turn_complete=False)
        fields.update(content)
        return types.SimpleNamespace(data=data, server_content=types.SimpleNamespace(**fields), tool_call=None,
                                     session_resumption_update=None, go_away=None, usage_metadata=None)

    def session(replies):
        async def receive():
            for r in replies:
                yield r
            await asyncio.sleep(3600)
        return types.SimpleNamespace(receive=receive)

    async def run_reply(on: bool):
        eleven_voice.set_enabled(on)
        me = MagicMock()
        me.audio_in_queue, me._turn_done_event = asyncio.Queue(), asyncio.Event()
        me._interrupted, me._generating, me._vision_close_pending, me._is_speaking = False, False, False, False
        me._dashboard, me._last_out_logged, me._pending_vision = None, "", None
        me._queue_voice = lambda pcm: main.JarvisLive._queue_voice(me, pcm)
        me._voice_finished = lambda: main.JarvisLive._voice_finished(me)
        me._eleven = eleven_voice.ElevenVoice(me._queue_voice, me._voice_finished, log=lambda t: None, make=lambda: engine)
        words = types.SimpleNamespace(text="Hello there, how is it going today?")
        me.session = session([reply(data=GOOGLE), reply(output_transcription=words), reply(turn_complete=True)])
        task = asyncio.create_task(main.JarvisLive._receive_audio(me))
        await asyncio.sleep(0.01)
        early = me._turn_done_event.is_set()
        await asyncio.sleep(0.4)
        task.cancel()
        sound = b""
        while not me.audio_in_queue.empty():
            sound += me.audio_in_queue.get_nowait()
        return early, me._turn_done_event.is_set(), sound

    early, done, sound = asyncio.run(run_reply(True))
    assert sound == b"e" * 5000 and engine.heard == ["Hello there, how is it going today?"]
    assert not early and done, "the turn ends only after the voice has finished speaking"
    early, done, sound = asyncio.run(run_reply(False))
    assert sound == GOOGLE and done, "switched off: exactly as before"
