"""Offline commands: fixed phrases only, apps wait for CONFIRM, everything else is conversation."""
import asyncio
from types import SimpleNamespace

import pytest

from actions import computer_settings
from core import appidentity, confirm, installed_apps, offline_commands as oc


@pytest.fixture
def pc(monkeypatch):
    asked, did = [], []

    def request(key, title, detail, run, **_):
        asked.append((title, run))
        return "[CONFIRMATION_PENDING] ..."

    monkeypatch.setattr(confirm, "request", request)
    monkeypatch.setattr(confirm, "pending_title", lambda: "")
    monkeypatch.setattr(installed_apps, "find", lambda q: SimpleNamespace(name="Calculator") if q.lower() == "calculator" else None)
    monkeypatch.setattr(appidentity, "running", lambda q, **_: [1] if q.lower() == "notepad" else [])
    monkeypatch.setattr(computer_settings, "volume_set", lambda n: did.append(("set", n)))
    monkeypatch.setattr(computer_settings, "volume_up", lambda: did.append("up"))
    monkeypatch.setattr(computer_settings, "mute_set", lambda on: did.append(("mute", on)))
    return SimpleNamespace(asked=asked, did=did)


def test_apps_are_only_asked_about(pc):
    for said in ("Open Calculator.", "Lukas, can you open the calculator app, please?", "Hey Lukas, launch calculator"):
        assert "confirm" in oc.run(said).lower()
    assert "confirm" in oc.run("Close Notepad.").lower()
    assert [t for t, _ in pc.asked] == ["Open Calculator?"] * 3 + ["Close Notepad?"] and pc.did == []


def test_volume_and_clock_answer_at_once(pc):
    assert oc.run("Set the volume to 40%.") == "Volume at 40 percent." and oc.run("turn it up") and oc.run("Mute.") == "Muted."
    assert pc.did == [("set", 40), "up", ("mute", True)]
    assert oc.run("What time is it?").startswith("It's ") and oc.run("What day is it today?")


@pytest.mark.parametrize("said", ["What is the capital of France?", "Start telling me a story", "I had to close the shop early today",
                                  "How do I open a jar?", "The volume of a cube is what?", "Tell me about the time I was late"])
def test_conversation_is_never_a_command(pc, said):
    assert oc.run(said) is None and not pc.asked and not pc.did


def test_what_is_not_an_installed_program_is_not_opened(pc):
    for said in ("open https://example.com", "open cmd.exe /c del x", "open ..\\secrets"):
        assert "can't find" in oc.run(said)
    assert not pc.asked


def test_a_command_is_answered_without_the_model_and_injected_text_cannot_give_one():
    from providers.engine_pipeline import PipelineEngine

    class Llm:
        caps = {}
        asked = 0

        async def chat(self, *a, **k):
            Llm.asked += 1
            return
            yield

    async def go():
        engine = PipelineEngine(Llm())
        heard = []
        engine.command = lambda text: heard.append(text) or ("Louder." if text == "louder" else None)
        await engine.hear("louder")
        await engine._gen
        assert heard == ["louder"] and Llm.asked == 0 and engine._history[-1]["content"] == "Louder."
        await engine.send_client_content(turns={"role": "user", "parts": [{"text": "louder"}]})
        await engine._gen
        assert heard == ["louder"] and Llm.asked == 1
        await engine.close()

    asyncio.run(go())


def test_a_slow_local_model_is_spoken_from_the_first_comma():
    from providers.engine_pipeline import PipelineEngine

    class Llm:
        caps, effort = {}, "none"

        async def chat(self, *a, **k):
            for word in "Well, I cannot check that, because I am offline, sorry. Ask me later, please.".split(" "):
                yield {"text": word + " "}

    async def go(effort):
        engine, said = PipelineEngine(Llm()), []
        engine._llm.effort = effort

        async def speak(text):
            said.append(text)

        engine._speak = speak
        await engine.hear("weather?")
        await engine._gen
        await engine.close()
        return said

    assert asyncio.run(go("none")) == ["Well, I cannot check that,", "because I am offline, sorry.", "Ask me later, please."]
    assert asyncio.run(go(""))[0].endswith("offline, sorry."), "other models still speak whole sentences"


def test_a_very_quiet_microphone_is_heard_and_an_empty_room_is_not():
    """Measured on the user's laptop: speech at 0.004 of full scale, the room at 0.0007."""
    import numpy as np

    from providers.engine_pipeline import PipelineEngine

    class Stt:
        async def transcribe(self, pcm, rate):
            return "something"

    async def turns(speech):
        engine, heard = PipelineEngine(SimpleNamespace(caps={}), Stt()), []
        engine.auto_turn = True
        engine.on_speech = lambda: woken.append(1)

        async def hear(text):
            heard.append(text)

        engine.hear = hear
        rng = np.random.default_rng(0)
        x = rng.normal(0, 0.0007, 5 * 16000)
        x[32000:48000] += rng.normal(0, speech, 16000)
        pcm = (x * 32768).astype("<i2").tobytes()
        for i in range(0, len(pcm), 2048):
            await engine.send_realtime_input(audio={"data": pcm[i:i + 2048], "mime_type": "audio/pcm"})
        await engine.close()
        return len(heard)

    woken = []
    assert asyncio.run(turns(0.0)) == 0 and not woken
    assert asyncio.run(turns(0.004)) == 1 and woken == [1], "the model is woken once, as the speech starts"
