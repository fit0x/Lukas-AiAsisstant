"""
core/mic.py - never listen to a dead microphone.

Windows can keep an old microphone as the default while the one in use is another, such as a Bluetooth headset. A
working microphone always carries a little hiss; one that gives perfect silence is not hearing anything. When that
happens, the other microphones are tried and the first one with real sound is used.
"""
from __future__ import annotations

import time

import numpy as np

DEAD_PEAK = 3                       # of 32767: a live microphone never stays below this
RATE = 16000


def peak(block) -> int:
    return int(np.abs(np.asarray(block, np.int32)).max(initial=0))


class Silence:
    """Decides, block by block, when a microphone counts as dead."""
    NEVER_HEARD, HEARD_BEFORE = 4.0, 30.0       # some headsets go fully quiet between words, so be patient with those

    def __init__(self, clock=time.monotonic):
        self.clock, self.heard = clock, False
        self.since = clock()

    def note(self, block):
        if peak(block) > DEAD_PEAK:
            self.heard, self.since = True, self.clock()

    @property
    def dead(self):
        return self.clock() - self.since > (self.HEARD_BEFORE if self.heard else self.NEVER_HEARD)


def connected() -> list[str]:
    """Names of the recording devices Windows has right now, the one meant for calls first."""
    try:
        import comtypes
        from pycaw.constants import CLSID_MMDeviceEnumerator
        from pycaw.pycaw import AudioUtilities, IMMDeviceEnumerator
        comtypes.CoInitialize()
        e = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, comtypes.CLSCTX_INPROC_SERVER)
        name = lambda d: AudioUtilities.CreateDevice(d).FriendlyName or ""
        all_ = e.EnumAudioEndpoints(1, 1)
        names = [name(all_.Item(i)) for i in range(all_.GetCount())]
        try:
            calls = name(e.GetDefaultAudioEndpoint(1, 2))
        except Exception:
            calls = ""
        return sorted((n for n in names if n), key=lambda n: n != calls)
    except Exception as err:
        print(f"[Mic] devices not listed: {err!r}")
        return []


def known() -> list[tuple[int, str]]:
    """Recording devices the sound library knows: (number, name)."""
    import sounddevice as sd
    apis = [a["name"] for a in sd.query_hostapis()]
    out = []
    for wanted in ("Windows DirectSound", "MME"):
        out += [(i, d["name"]) for i, d in enumerate(sd.query_devices())
                if d["max_input_channels"] > 0 and apis[d["hostapi"]] == wanted and "Primary Sound" not in d["name"] and "Sound Mapper" not in d["name"]]
    return out


def listen(device, seconds=1.0) -> int:
    """How much this microphone picks up. Only the loudest value is looked at; nothing is kept."""
    import sounddevice as sd
    got = []
    with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=800, device=device, callback=lambda x, *_: got.append(peak(x))):
        time.sleep(seconds)
    return max(got[len(got) // 3:], default=0)


def find(test=listen, names=None, devices=None):
    """(device, name) of a microphone with real sound, or (None, '') . Also says when a new one is not known yet."""
    names = connected() if names is None else names
    devices = known() if devices is None else devices
    same = lambda a, b: a[:28] == b[:28]
    for name in names:
        for i, dev in devices:
            if same(dev, name):
                try:
                    if test(i) > DEAD_PEAK:
                        return i, dev
                except Exception as e:
                    print(f"[Mic] {dev}: {str(e)[:80]}")
    missing = [n for n in names if not any(same(d, n) for _, d in devices)]
    return None, ("new:" + missing[0] if missing else "")


def report(test=listen, names=None, devices=None) -> str:
    """A measured answer to "is my microphone working?"."""
    names = connected() if names is None else names
    devices = known() if devices is None else devices
    lines = []
    for name in names:
        i = next((i for i, d in devices if d[:28] == name[:28]), None)
        try:
            level = test(i) if i is not None else None
        except Exception as e:
            lines.append(f"{name}: could not be opened ({str(e)[:60]})")
            continue
        lines.append(f"{name}: " + ("connected after Lukas started, restart Lukas to use it" if level is None else
                                    "DEAD, complete silence in every program" if level <= DEAD_PEAK else f"working, loudest level {level} of 32767"))
    return "Measured just now. " + ("; ".join(lines) or "Windows has no microphone connected") + ". Tell the user exactly this. A dead microphone is not a problem inside Lukas."
