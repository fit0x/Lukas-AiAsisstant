"""Run Lukas's window and offline conversation for a long time, and stop it if it misbehaves.

    python tools/soak.py --minutes 45 --max-mb 900 --max-cpu 60

A second process does the work: hidden window, a spoken offline question each minute, no internet, nothing saved.
This one watches it and ends it when time is up, memory or CPU passes the limit, or it goes quiet for two minutes.
"""
import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
QUIET = 120


def _family(process) -> list:
    """The process and all it started: a venv's python.exe is only a launcher for the real one."""
    try:
        return [process, *process.children(recursive=True)]
    except psutil.NoSuchProcess:
        return []


def _total(processes, read) -> float:
    total = 0.0
    for p in processes:
        try:
            total += read(p)
        except psutil.NoSuchProcess:
            pass
    return total


def watch(command: list, minutes: float, max_mb: float, max_cpu: float, every: float = 15, say=print) -> str:
    """Run `command` under the limits and return why it ended."""
    child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", cwd=ROOT)
    heard, tail = [time.monotonic()], []

    def listen():
        for line in child.stdout:
            heard[0] = time.monotonic()
            tail.append(line.rstrip())
            if line.startswith(("turn", "error")):
                say(line.rstrip())

    threading.Thread(target=listen, daemon=True).start()
    process, start, hot, why, rows = psutil.Process(child.pid), time.monotonic(), 0, "", []
    used, sampled = 0.0, start
    while child.poll() is None and not why:
        time.sleep(every)
        family, now = _family(process), time.monotonic()
        if not family:
            break
        mb = _total(family, lambda p: p.memory_info().rss) / 1e6
        seconds = _total(family, lambda p: sum(p.cpu_times()[:2]))
        cpu, used, sampled = 100 * (seconds - used) / (now - sampled) / psutil.cpu_count(), seconds, now
        age = (time.monotonic() - start) / 60
        rows.append(mb)
        say(f"{age:5.1f} min  {mb:4.0f} MB  {cpu:3.0f}% of the PC  {_total(family, lambda p: p.num_threads()):.0f} threads")
        hot = hot + 1 if cpu > max_cpu else 0
        why = (f"memory passed {max_mb:.0f} MB" if mb > max_mb else f"CPU stayed over {max_cpu:.0f}%" if hot >= 4 else
               "it stopped responding" if time.monotonic() - heard[0] > QUIET else "time is up" if age >= minutes else "")
    for p in _family(process):
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    child.wait()
    why = why or f"it ended by itself with code {child.returncode}: {' / '.join(tail[-3:])}"
    if len(rows) > 8:
        quarter = len(rows) // 4
        say(f"memory: {sum(rows[quarter:2 * quarter]) / quarter:.0f} MB in the second quarter, "
            f"{sum(rows[-quarter:]) / quarter:.0f} MB in the last, {max(rows):.0f} MB at most")
    say(f"ended: {why}")
    return why


def work() -> None:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, str(ROOT / "app"))
    import asyncio

    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    from core import local_only
    local_only.install()
    local_only._apply(True)
    import memory.config_manager as cm
    cm.update_config = cm.save_provider_config = lambda *a, **k: None
    sys.excepthook = lambda kind, e, _tb: print(f"error {kind.__name__}: {e}", flush=True)
    from gui.window import MainWindow
    from providers import audio, registry
    from providers.engine_pipeline import PipelineEngine

    window = MainWindow(str(ROOT / "app" / "face.png"))
    window.show()
    states, tick = ("LISTENING", "THINKING", "SPEAKING", "IDLE"), [0]

    def busy():
        tick[0] += 1
        window._apply_state(states[tick[0] % 4])
        window._log.append_log(f"SYS: step {tick[0]}")
        window._refresh_tasks()
        if tick[0] % 20 == 0:
            window.set_zen(not window.hud.zen)
        print("alive", flush=True)

    timer = QTimer()
    timer.timeout.connect(busy)
    timer.start(5000)

    async def talk():
        part = lambda slot: registry.build(local_only.PIPELINE[slot], local_only.provider_config(local_only.PIPELINE[slot], {}))
        voice, engine = part("tts"), PipelineEngine(part("llm"), part("stt"), part("tts"))
        engine._system, engine._history_chars = "You are Lukas. Answer in one short sentence.", 3000
        await engine.warmup()
        questions = ("What is the capital of Japan?", "Tell me a short joke.", "How many legs does a spider have?")
        for n in range(10 ** 6):
            pcm = b"".join([c async for c in voice.speak(questions[n % 3])])
            engine._mic, began = [audio.resample(pcm, audio.SPEAKER_RATE, audio.MIC_RATE)], time.monotonic()
            first = None
            heard = await engine.flush_microphone()
            async for message in engine.receive():
                if message.data and first is None:
                    first = time.monotonic() - began
                if message.server_content and message.server_content.turn_complete:
                    break
            print(f"turn {n + 1}: heard {heard!r}, voice after {first or -1:.1f}s", flush=True)
            await asyncio.sleep(60)

    def conversation():
        try:
            asyncio.run(talk())
        except Exception as e:
            print(f"error in the conversation: {type(e).__name__}: {e}", flush=True)

    threading.Thread(target=conversation, daemon=True).start()
    app.exec()


if __name__ == "__main__":
    if "--work" in sys.argv:
        work()
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("--minutes", type=float, default=45)
        parser.add_argument("--max-mb", type=float, default=900)
        parser.add_argument("--max-cpu", type=float, default=60)
        a = parser.parse_args()
        sys.exit(watch([sys.executable, "-X", "utf8", __file__, "--work"], a.minutes, a.max_mb, a.max_cpu) != "time is up")
