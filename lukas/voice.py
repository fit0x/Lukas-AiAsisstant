"""Speech in (local Whisper) and speech out (Microsoft Edge voices)."""
import asyncio, io, re
import httpx
from .store import DATA, secrets, settings

MODELS = {"wake": "base", "command": "small"}
FOLDER = DATA / "whisper"
_loaded, _lock = {}, asyncio.Lock()
# Spellings the small model really produces for "Hey Lukas" and "يا لوكاس".
WAKE = re.compile(r"^\W*(?:(?:hey|hej|hei|hay|hi|hello|ok|okay|y\s?a|yo|هاي|هي|مرحبا|اهلا|أهلا)\W+)?(?:يا\s*)?"
                  r"(?:lukas|lucas|luka|luca|lukaz|loukas|lookas|lukus|lucus|ل[وُ]?[كقغج]ا?[سصز]|لوكا)\b\W*", re.I)


def ready():
    return all((FOLDER / f"{m}.ok").exists() for m in MODELS.values())


async def install():
    """Download the speech models from Hugging Face (about 630 MB). Runs only when the user presses the button."""
    from faster_whisper import WhisperModel

    def go():
        FOLDER.mkdir(exist_ok=True)
        for m in MODELS.values():
            WhisperModel(m, device="cpu", compute_type="int8", download_root=str(FOLDER))
            (FOLDER / f"{m}.ok").touch()
    async with _lock:
        await asyncio.to_thread(go)


def decode(audio: bytes):
    """Any audio file to 16 kHz mono samples. Done here because faster-whisper's own reader breaks with newer PyAV."""
    import av
    import numpy as np
    resampler, parts = av.AudioResampler(format="s16", layout="mono", rate=16000), []
    with av.open(io.BytesIO(audio)) as f:
        for frame in f.decode(audio=0):
            parts += [r.to_ndarray().reshape(-1) for r in resampler.resample(frame)]
    parts += [r.to_ndarray().reshape(-1) for r in resampler.resample(None)]
    return np.concatenate(parts).astype(np.float32) / 32768 if parts else np.zeros(16000, np.float32)


def load(kind):
    from faster_whisper import WhisperModel
    name = MODELS[kind]
    if name not in _loaded:
        _loaded[name] = WhisperModel(name, device="cpu", compute_type="int8", download_root=str(FOLDER), local_files_only=True)
    return _loaded[name]


async def warm():
    """Load both models when the microphone is switched on, so the first question isn't slow."""
    if ready():
        async with _lock:
            await asyncio.to_thread(lambda: [load(k) for k in MODELS])


HINT = {"ar": "يا لوكاس، كيف الطقس اليوم؟ افتح المتصفح. ذكرني.", "en": "Hey Lukas, what's the weather today? Open Chrome. Remind me."}


def clear_english(audio: bytes, text: str) -> bool:
    """The small model is reliable for plain English, so a second, slower pass isn't needed."""
    if not text.isascii() or len(text.split()) < 4:
        return False
    return dict(load("wake").detect_language(decode(audio))[2]).get("en", 0) > 0.85


async def transcribe(audio: bytes, kind="command") -> str:
    if not ready():
        raise RuntimeError("Speech isn't installed yet. Press Install speech in Settings.")

    def go():
        sound = decode(audio)
        if kind == "wake":
            parts, _ = load(kind).transcribe(sound, vad_filter=True, beam_size=1, condition_on_previous_text=False)
        else:       # the hint is only used once Lukas is awake, so it can't cause false wake-ups
            _, _, odds = load("wake").detect_language(sound)
            odds = dict(odds)
            lang = "ar" if odds.get("ar", 0) > odds.get("en", 0) else "en"
            parts, _ = load(kind).transcribe(sound, vad_filter=True, beam_size=1, language=lang, initial_prompt=HINT[lang],
                                             condition_on_previous_text=False)
        return " ".join(p.text.strip() for p in parts if p.no_speech_prob < 0.7).strip()
    async with _lock:
        return await asyncio.to_thread(go)


async def understand(audio: bytes, private=True) -> str:
    """The command itself: online if the user chose that and this isn't private, otherwise on this PC."""
    key = secrets.get("groq_key")
    if settings.get("online_speech") and key and not private:
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await c.post("https://api.groq.com/openai/v1/audio/transcriptions", headers={"Authorization": f"Bearer {key}"},
                                 files={"file": ("speech.wav", audio)}, data={"model": "whisper-large-v3-turbo", "temperature": "0", "prompt": HINT["ar"] + " " + HINT["en"]})
            r.raise_for_status()
            return r.json()["text"].strip()
        except (httpx.HTTPError, KeyError, ValueError):
            pass            # busy or offline: use this PC instead
    return await transcribe(audio)


def after_wake(text):
    """None if the name wasn't said first, otherwise the rest of the sentence."""
    m = WAKE.match(text)
    return text[m.end():].strip() if m else None


async def listen(audio: bytes, awake: bool, private=True):
    """While asleep only the small local model hears anything, and only a sentence starting with the name counts."""
    if awake:
        text = await understand(audio, private)
        rest = after_wake(text)
        return {"woke": True, "text": text if rest is None else rest}
    rest = after_wake(await transcribe(audio, "wake"))
    if rest is None:
        return {"woke": False, "text": ""}
    if not rest:
        return {"woke": True, "text": ""}
    if not (settings.get("online_speech") and not private) and await asyncio.to_thread(clear_english, audio, rest):
        return {"woke": True, "text": rest}
    text = await understand(audio, private)
    better = after_wake(text)
    return {"woke": True, "text": better if better is not None else rest}


VOICES = {
    "en": {"en-US-AndrewNeural": "Andrew, gentle and warm (fast)", "en-US-BrianMultilingualNeural": "Brian, soft and relaxed (most human)",
           "en-US-AvaMultilingualNeural": "Ava, gentle woman (most human)", "en-US-EmmaMultilingualNeural": "Emma, bright woman (most human)",
           "en-GB-RyanNeural": "Ryan, closest to Jarvis (British man)", "en-GB-ThomasNeural": "Thomas, calm (British man)", "en-GB-SoniaNeural": "Sonia, clear (British woman)",
           "en-US-ChristopherNeural": "Christopher, deep (US man)"},
    "ar": {"ar-QA-MoazNeural": "Moaz (Qatar, man)", "ar-QA-AmalNeural": "Amal (Qatar, woman)", "ar-SA-HamedNeural": "Hamed (Saudi, man)", "ar-SA-ZariyahNeural": "Zariyah (Saudi, woman)",
           "ar-AE-HamdanNeural": "Hamdan (UAE, man)", "ar-KW-FahedNeural": "Fahed (Kuwait, man)", "ar-EG-ShakirNeural": "Shakir (Egypt, man)", "ar-EG-SalmaNeural": "Salma (Egypt, woman)"}}
RATES = {"-10%": "Slow", "-5%": "Gentle", "+0%": "Normal", "+12%": "Faster", "+25%": "Very fast"}


BACKUP = {"en": "en-US-AndrewNeural", "ar": "ar-SA-HamedNeural"}


async def stream(text: str):
    """Sound as soon as it exists. If the chosen voice is slow to start, a similar fast one takes over."""
    import edge_tts
    text = re.sub(r"https?://\S+|[*_#`]", "", text)[:2500].strip() or "."
    lang = "ar" if len(re.findall(r"[\u0600-\u06ff]", text)) * 2 > len(re.findall(r"[A-Za-z]", text)) else "en"
    names = list(dict.fromkeys([settings.get("voice_" + lang), BACKUP[lang]]))

    async def start(name):
        parts = edge_tts.Communicate(text, name, rate=settings.get("voice_rate")).stream()
        async for p in parts:
            if p["type"] == "audio":
                return p["data"], parts
        raise RuntimeError("no sound")
    running, chosen, error = set(), None, RuntimeError("no sound")
    try:
        while names or running:
            if names:
                running.add(asyncio.create_task(start(names.pop(0))))
            done, running = await asyncio.wait(running, timeout=2.5 if names else 20, return_when=asyncio.FIRST_COMPLETED)
            if not done and not names:
                break
            for t in done:
                if t.exception():
                    error = t.exception()
                elif not chosen:
                    chosen = t.result()
            if chosen:
                break
    finally:
        for t in running:
            t.cancel()
    if not chosen:
        raise error
    yield chosen[0]
    async for p in chosen[1]:
        if p["type"] == "audio":
            yield p["data"]


async def speak(text: str, voice: str = "", rate: str = "") -> bytes:
    """Sends the text to Microsoft's voice service, so private replies must not come here."""
    import edge_tts
    arabic = len(re.findall(r"[\u0600-\u06ff]", text)) * 2 > len(re.findall(r"[A-Za-z]", text))
    voice = voice or settings.get("voice_ar" if arabic else "voice_en")
    text = re.sub(r"https?://\S+|[*_#`]", "", text)[:1500] or "."
    for attempt in (1, 2):
        out = b""
        try:
            async for part in edge_tts.Communicate(text, voice, rate=rate or settings.get("voice_rate")).stream():
                if part["type"] == "audio":
                    out += part["data"]
            return out
        except Exception:
            if attempt == 2:
                raise
