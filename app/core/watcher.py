"""
core/watcher.py - Lukas's eyes: always knows what is in front, and shows the live conversation the screen.

Two layers, on purpose:
  * locally, all the time: which window is in front and since when. Nothing leaves the computer.
  * while Lukas is awake: pictures of the screen go into the live session, at most one a second and only when
    something changed. None while asleep, while a password field is in use, or on banking and password pages.
"""
from __future__ import annotations

import collections, io, os, re, threading, time

from core import screenview

PRIVATE = re.compile(r"\b(bank|banking|paypal|password|passwords|1password|bitwarden|lastpass|keepass|incognito|inprivate|private browsing|sign[- ]?in|log[- ]?in|"
                     r"checkout|credit card|wallet|authenticator)\b|بنك|مصرف|كلمة المرور|تسجيل الدخول|بطاقة", re.I)
BROWSERS = ("chrome", "msedge", "firefox", "brave", "opera", "vivaldi")
GAME_HINT = re.compile(r"\\(steamapps|epic games|riot games|games|xboxgames|\.minecraft|prismlauncher|curseforge)\\|\\(javaw?|robloxplayerbeta|minecraft[^\\]*)\.exe$", re.I)
WIDTH = 1280
MIN_GAP = 5.0           # seconds between the pictures sent on its own; asking about the screen sends one at once


class Watcher:
    def __init__(self):
        self.history = collections.deque(maxlen=300)     # {"hwnd", "pid", "app", "title", "since"}
        self.enabled, self.send, self.awake = True, None, lambda: False
        self._last, self._sent_at, self.frames, self.held = None, 0.0, 0, ""
        self._pause = (0.0, "")

    # -- what is in front ------------------------------------------------------

    def note(self):
        """The front window, ignoring Lukas itself and the desktop."""
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        u.GetForegroundWindow.restype = wintypes.HWND
        h = u.GetForegroundWindow()
        if not h:
            return None
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(pid))
        if screenview.is_own_pid(pid.value) or pid.value in screenview._desktop_shell_pids():
            return None
        n = u.GetWindowTextLengthW(wintypes.HWND(h))
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(wintypes.HWND(h), buf, n + 1)
        if not buf.value.strip():
            return None
        last = self.history[-1] if self.history else None
        if not last or last["hwnd"] != h or last["title"] != buf.value:
            try:
                import psutil
                app = psutil.Process(pid.value).name()
            except Exception:
                app = ""
            self.history.append({"hwnd": h, "pid": pid.value, "app": app, "title": buf.value, "since": time.time()})
        return self.history[-1]

    def recent(self, limit=12):
        """Different windows, the latest first."""
        seen, out = set(), []
        for w in reversed(self.history):
            if w["hwnd"] not in seen:
                seen.add(w["hwnd"])
                out.append(w)
        return out[:limit]

    # -- live pictures -----------------------------------------------------------

    def pause(self, why, seconds):
        self._pause, self._last = (time.monotonic() + seconds, why), None

    def paused(self):
        return self._pause[1] if time.monotonic() < self._pause[0] else ""

    def reason_to_hold(self, window):
        if self.paused():
            return self.paused()
        if window and PRIVATE.search(window["title"]):
            return "a private page is open"
        if _password_focused():
            return "a password field is in use"
        return ""

    def picture(self):
        """A JPEG if the screen changed since the last one, else None."""
        import numpy as np
        image, _, _ = screenview.capture()
        small = np.asarray(image.convert("L").resize((48, 27)), np.int16)
        moved = self._last is None or float(np.abs(small - self._last).mean()) > 0.8
        if not moved and time.monotonic() - self._sent_at < 20:
            return None
        self._last, self._sent_at = small, time.monotonic()
        image.thumbnail((WIDTH, WIDTH))
        b = io.BytesIO()
        image.save(b, "JPEG", quality=62)
        return b.getvalue()

    def loop(self):
        while True:
            time.sleep(1.0)
            try:
                window = self.note()
                if not (self.enabled and self.send and self.awake()):
                    self._last = None
                    continue
                self.held = self.reason_to_hold(window or (self.history[-1] if self.history else None))
                if self.held:
                    self._last = None
                    continue
                if time.monotonic() - self._sent_at < MIN_GAP:
                    continue                # fewer pictures keep the conversation short, so replies stay quick
                shot = self.picture()
                if shot:
                    self.send(shot)
                    self.frames += 1
            except Exception as e:
                print(f"[Watcher] {type(e).__name__}: {e}")
                time.sleep(4)

    def start(self, send, awake, enabled=True):
        self.send, self.awake, self.enabled = send, awake, enabled
        threading.Thread(target=self.loop, daemon=True, name="lukas-eyes").start()


_uia = threading.local()


def _password_focused():
    try:
        if not hasattr(_uia, "it"):
            import comtypes, comtypes.client
            comtypes.CoInitialize()
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as c
            _uia.it = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=c.IUIAutomation)
        return bool(_uia.it.GetFocusedElement().CurrentIsPassword)
    except Exception:
        return False


watcher = Watcher()


# -- closing the right window -----------------------------------------------------

def _exe(pid):
    try:
        import psutil
        return psutil.Process(pid).exe()
    except Exception:
        return ""


def _covers_screen(hwnd):
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    m = screenview.monitor_rect()
    return r.left <= m["left"] and r.top <= m["top"] and r.right >= m["left"] + m["width"] and r.bottom >= m["top"] + m["height"]


def is_game(w):
    app = w["process"].lower()
    if app.startswith(BROWSERS):
        return False
    return bool(GAME_HINT.search(_exe(w["pid"]))) or (not w["minimized"] and _covers_screen(w["hwnd"]))


def choose(target, windows, recent, game=is_game):
    """(windows to close, question). Never a guess: with no clear answer there is a question instead."""
    said = " ".join(target.casefold().split())
    names = lambda ws: ", ".join(dict.fromkeys(w["product"] or w["process"] for w in ws)) or "nothing"
    by_time = {w["hwnd"]: i for i, w in enumerate(recent)}
    ordered = sorted(windows, key=lambda w: by_time.get(w["hwnd"], 999))
    if re.search(r"\b(game|minecraft|roblox)\b|لعبة|اللعبة", said):
        games = [w for w in ordered if game(w)]
        named = [w for w in games if any(x in w["title"].casefold() for x in said.split() if x not in ("the", "game", "my"))]
        if named or len(games) == 1:
            return (named or games)[:1], ""
        return [], f"Which one is the game? Open now: {names(windows)}." if not games else f"Which game? {names(games)}."
    if said in ("", "it", "this", "that", "this window", "current", "front", "the window", "active window"):
        return (ordered[:1], "") if ordered and ordered[0]["hwnd"] in by_time else ([], f"Which one? Open now: {names(windows)}.")
    words = [x for x in re.findall(r"\w+", said) if x not in ("the", "my", "app", "window", "program", "google", "microsoft")] or re.findall(r"\w+", said)
    label = lambda w: f"{w['product']} {w['process']}".casefold()
    hits = [w for w in ordered if all(x in label(w) for x in words)]
    if hits:
        return hits, ""
    hits = [w for w in ordered if all(x in w["title"].casefold() for x in words)]
    if len(hits) == 1:
        return hits, ""
    return [], (f"Which one? {'; '.join(w['title'][:50] for w in hits[:4])}." if hits else "")


def close_program(target, wait=6.0):
    """Ask the right windows to close, then look whether they are really gone."""
    import ctypes
    from ctypes import wintypes
    windows = screenview.taskbar_windows()
    picked, question = choose(target, windows, watcher.recent())
    if question:
        return f"status=ask Nothing was closed. {question}"
    if not picked:
        return None                                  # no window: maybe a background program
    u = ctypes.windll.user32
    for w in picked:
        u.PostMessageW(wintypes.HWND(w["hwnd"]), 0x0010, 0, 0)      # WM_CLOSE: the program may still ask to save
    name, end = picked[0]["product"] or picked[0]["process"], time.monotonic() + wait
    left = picked
    while left and time.monotonic() < end:
        time.sleep(0.25)
        left = [w for w in left if u.IsWindow(wintypes.HWND(w["hwnd"])) and u.IsWindowVisible(wintypes.HWND(w["hwnd"]))]
    if not left:
        return f"status=done {name} is closed. Its window is gone from the screen."
    return (f"status=failed {name} is still open. It may be asking to save something: use look_at_app to see and press the right button, "
            f"or offer manage_app force_close.")
