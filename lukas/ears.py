"""Listening and speaking while the Lukas window is closed. When it is open, the window does both."""
import asyncio, io, wave
import numpy as np
from . import voice
from .agent import agent
from .hub import hub
from .store import settings

RATE, BLOCK = 16000, 800            # 50 ms


def cutter():
    """Feeds on 50 ms blocks and returns a finished sentence, or None."""
    before, clip, quiet, noise = [], None, 0, 0.004

    def feed(x):
        nonlocal before, clip, quiet, noise
        rms = float(np.sqrt(np.mean(x * x)))
        loud = rms > max(0.012, noise * 3)
        if clip is None:
            if not loud:
                noise = noise * 0.98 + rms * 0.02
            before = (before + [x])[-8:]
            if loud:
                clip, before, quiet = before, [], 0
            return None
        clip.append(x)
        quiet = 0 if loud else quiet + 1
        if quiet > 14 or len(clip) > 400:
            done, clip = clip, None
            return np.concatenate(done) if len(done) > 26 else None
        return None
    return feed


def to_wav(x):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return b.getvalue()


async def say(text):
    """Play the voice through the PC speakers while it arrives."""
    import av, sounddevice as sd
    codec, res = av.CodecContext.create("mp3", "r"), av.AudioResampler(format="s16", layout="mono", rate=24000)
    text = "\n".join(line for line in text.splitlines() if not line.startswith("["))
    with sd.RawOutputStream(samplerate=24000, channels=1, dtype="int16") as out:
        async for data in voice.stream(text):
            for packet in codec.parse(data):
                for frame in codec.decode(packet):
                    for f in res.resample(frame):
                        await asyncio.to_thread(out.write, f.to_ndarray().astype(np.int16).tobytes())
        await asyncio.sleep(0.4)


async def listen_once(queue):
    """One listening session, until the window opens or listening is switched off."""
    import sounddevice as sd
    loop, feed, awake = asyncio.get_running_loop(), cutter(), 0.0
    await voice.warm()

    def on_audio(data, *_):
        loop.call_soon_threadsafe(queue.put_nowait, data[:, 0].copy())
    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK, callback=on_audio):
        while settings.get("listen") and not hub.screens:
            try:
                clip = feed(await asyncio.wait_for(queue.get(), 2))
            except asyncio.TimeoutError:
                continue
            if clip is None:
                continue
            heard = await voice.listen(to_wav(clip), loop.time() < awake, private=False)
            if heard["woke"] and heard["text"]:
                answer, _ = await agent.run(heard["text"], "voice")
                if not hub.screens:
                    await say(answer)
                awake = loop.time() + 8
            elif heard["woke"]:
                awake = loop.time() + 10
            while not queue.empty():            # forget what was heard while busy, including Lukas's own voice
                queue.get_nowait()
            feed = cutter()


async def loop():
    while True:
        await asyncio.sleep(3)
        try:
            if settings.get("listen") and not hub.screens and voice.ready():
                await listen_once(asyncio.Queue())
        except Exception as e:
            print("Background listening:", type(e).__name__, e, flush=True)
            await asyncio.sleep(20)             # for example no microphone right now
