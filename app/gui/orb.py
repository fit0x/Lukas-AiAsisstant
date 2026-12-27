"""
gui/orb.py - Lukas on the screen: a sphere of particles that floats around, and a wave along the bottom.

No words: the colour and the movement say what Lukas is doing.
    listening  green, drifting slowly          thinking  orange, circling quickly
    speaking   red, travelling and rippling with the voice
    connecting small and dim blue, only while the internet link is down        muted  grey

Mouse clicks pass straight through both, they never take the keyboard, and they are left out of the pictures Lukas
takes of the screen so that they cannot hide a button from it.
"""
from __future__ import annotations

import collections, math, random, sys, time

import numpy as np
from PyQt6.QtCore import QObject, QPointF, Qt, QTimer
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

COLORS = {"LISTENING": (0, 255, 110), "THINKING": (255, 140, 0), "SPEAKING": (255, 38, 38), "CONNECTING": (70, 120, 255), "MUTED": (150, 160, 175)}
SIZES = {"LISTENING": 0.72, "THINKING": 0.78, "SPEAKING": 1.0, "CONNECTING": 0.4, "MUTED": 0.4}
SPIN = {"LISTENING": 0.5, "THINKING": 2.4, "SPEAKING": 1.3, "CONNECTING": 0.15, "MUTED": 0.1}


def sphere(count):
    """The same even spread as the design it is based on: acos / sqrt spiral."""
    i = np.arange(count)
    phi = np.arccos(-1 + 2 * (i + 0.5) / count)
    theta = np.sqrt(count * np.pi) * phi
    return np.stack([np.cos(theta) * np.sin(phi), np.sin(theta) * np.sin(phi), np.cos(phi)], 1).astype(np.float32)


def draw_sphere(points, side, color, t, spin, wave, scale, gather=1.0, scatter=None):
    """Particles with a glow, as a see-through picture (side x side, premultiplied BGRA)."""
    p = points
    ripple = 1 + wave * (0.10 * np.sin(p[:, 1] * 6 + t * 7) + 0.07 * np.sin(p[:, 0] * 9 - t * 5) + 0.05 * np.sin(p[:, 2] * 13 + t * 9))
    p = p * ripple[:, None]
    if gather < 1 and scatter is not None:
        p = p * gather + scatter * (1 - gather)
    a, b = spin, 0.45 + 0.2 * math.sin(t * 0.3)
    x = p[:, 0] * math.cos(a) + p[:, 2] * math.sin(a)
    z = p[:, 2] * math.cos(a) - p[:, 0] * math.sin(a)
    y = p[:, 1] * math.cos(b) - z * math.sin(b)
    z = p[:, 1] * math.sin(b) + z * math.cos(b)
    r = side * 0.36 * scale / (1 - z * 0.12)
    px, py = (side / 2 + x * r).astype(np.int32), (side / 2 - y * r).astype(np.int32)
    ok = (px >= 0) & (px < side) & (py >= 0) & (py < side)
    light = (0.35 + 0.65 * (z + 1) / 2)[ok] * (0.9 + 1.5 * scale * scale)      # as bright when large as when small
    dots = np.bincount(py[ok] * side + px[ok], light, side * side).reshape(side, side).astype(np.float32)
    try:
        import cv2
        glow = cv2.GaussianBlur(dots, (0, 0), 1.0) * 1.5 + cv2.GaussianBlur(dots, (0, 0), side * 0.035) * 2.2
    except ImportError:
        glow = dots
    level = 1 - np.exp(-(dots * 0.75 + glow))
    white = np.clip(dots - 0.9, 0, 1) * 0.35
    out = np.empty((side, side, 4), np.uint8)
    for channel, c in ((2, color[0]), (1, color[1]), (0, color[2])):
        out[:, :, channel] = np.minimum(level * (c / 255 * (1 - white) + white), level) * 255
    out[:, :, 3] = level * 255
    return out


def _ghost(widget):
    """Above everything, never in the way."""
    widget.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                          | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def _hide_from_capture(widget):
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.SetWindowDisplayAffinity(int(widget.winId()), 0x11)
        except Exception:
            pass


class Orb(QWidget):
    SIDE = 300

    def __init__(self, brain):
        super().__init__()
        self.brain = brain
        _ghost(self)
        self.resize(self.SIDE, self.SIDE)
        self.points = sphere(3200)
        self.scatter = np.random.default_rng(7).uniform(-1.3, 1.3, self.points.shape).astype(np.float32)
        self.image, self.turn, self.x, self.y = None, 0.0, None, None

    def place(self, dt, t):
        """Where to be: a wandering path that is widest while speaking."""
        area = (QGuiApplication.primaryScreen() or self.screen()).availableGeometry()
        w, h, s = area.width() - self.SIDE, area.height() - self.SIDE, self.brain.state
        if s in ("CONNECTING", "MUTED"):
            tx, ty, pull = w + self.SIDE * 0.28, h + self.SIDE * 0.28, 1.2
        elif s == "SPEAKING":
            tx, ty, pull = w * (0.5 + 0.46 * math.sin(t * 0.42)), h * (0.5 + 0.42 * math.sin(t * 0.67 + 1)), 1.6
        elif s == "THINKING":
            tx, ty, pull = w * 0.84 + 70 * math.cos(t * 2.6), h * 0.68 + 70 * math.sin(t * 2.6), 3.0
        else:
            tx, ty, pull = w * (0.88 + 0.08 * math.sin(t * 0.25)), h * (0.62 + 0.24 * math.sin(t * 0.33)), 1.2
        if self.brain.opening:
            tx, ty, pull = w / 2, h / 2, 6
        tx, ty = area.x() + tx, area.y() + ty
        if self.x is None:
            self.x, self.y = tx, ty
        k = min(1.0, dt * pull)
        self.x, self.y = self.x + (tx - self.x) * k, self.y + (ty - self.y) * k
        self.move(round(self.x), round(self.y))

    def step(self, dt, t):
        b = self.brain
        self.turn += dt * b.spin
        gather = min(1.0, b.age / 1.8)
        gather = 1 - (1 - gather) ** 3
        self.image = draw_sphere(self.points, self.SIDE, b.color, t, self.turn, b.wave, b.size, gather, self.scatter)
        self.place(dt, t)
        self.update()

    def paintEvent(self, _event):
        if self.image is None:
            return
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.drawImage(self.rect(), QImage(self.image.data, self.SIDE, self.SIDE, self.SIDE * 4, QImage.Format.Format_ARGB32_Premultiplied))


class Wave(QWidget):
    """Soft lines along the bottom of the screen that move with the voice."""

    def __init__(self, brain):
        super().__init__()
        self.brain, self.fade = brain, 0.0
        _ghost(self)

    def step(self, dt, t):
        b = self.brain
        want = 1.0 if b.opening or b.state == "SPEAKING" else 0.6 if b.state == "THINKING" else 0.0
        self.fade += (want - self.fade) * min(1.0, dt * 3)
        if self.fade < 0.02:
            if self.isVisible():
                self.hide()
            return
        area = (QGuiApplication.primaryScreen() or self.screen()).availableGeometry()
        self.setGeometry(area.x(), area.y() + area.height() - 170, area.width(), 170)
        if not self.isVisible():
            self.show()
            _hide_from_capture(self)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, t, (r, g, b) = self.width(), self.height(), time.monotonic(), self.brain.color
        size = h * 0.3 * (0.2 + min(1.0, self.brain.wave) * 0.8)
        for i in range(4):
            path = QPainterPath()
            for n in range(0, 65):
                u = n / 64
                y = h * 0.55 + math.sin(math.pi * u) ** 2 * size * (math.sin(u * (9 + i * 2.5) + t * (3.2 + i * 0.7) + i) + 0.4 * math.sin(u * 21 - t * 4 + i * 2)) * (1 - i * 0.17)
                path.lineTo(QPointF(u * w, y)) if n else path.moveTo(QPointF(0, y))
            for width, strength in ((9, 0.16), (2.2, 0.85 - i * 0.16)):
                line = QLinearGradient(0, 0, w, 0)
                line.setColorAt(0, QColor(int(r), int(g), int(b), 0))
                line.setColorAt(0.5, QColor(int(r), int(g), int(b), int(255 * strength * self.fade)))
                line.setColorAt(1, QColor(int(r), int(g), int(b), 0))
                p.setPen(QPen(line, width))
                p.drawPath(path)


class Presence(QObject):
    """Turns what Lukas is doing into colour, size and movement for both."""
    OPENING = 3.2

    def __init__(self, window):
        super().__init__()
        self.window, self.state, self.level = window, "LISTENING", 0.0
        self.color, self.size, self.spin, self.wave = COLORS["LISTENING"], 0.5, 1.0, 0.6
        self.began = self.last = time.monotonic()
        self.phase = random.random() * 100
        self.spoken = collections.deque(maxlen=600)      # (when it is heard, how loud)
        self.real, self.think_from, self.think_to = "LISTENING", 0.0, 0.0
        self.orb, self.waves = Orb(self), Wave(self)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)

    @property
    def age(self):
        return time.monotonic() - self.began

    @property
    def opening(self):
        return self.age < self.OPENING

    def show(self, on=True):
        if on:
            self.began = self.last = time.monotonic()
            self.orb.show()
            _hide_from_capture(self.orb)
            self.timer.start(33)
        else:
            self.timer.stop()
            self.orb.hide()
            self.waves.hide()

    def set_state(self, state):
        self.real = state if state in COLORS else "LISTENING"
        if self.real == "THINKING":
            self.expect(20)
        elif self.real in ("SPEAKING", "CONNECTING"):
            self.think_to = 0.0

    def voice(self, frames, hop, at):
        """Loudness of Lukas's own voice, with the clock time each piece is heard. Called from the audio thread."""
        self.spoken.extend((at + i * hop, float(f[0])) for i, f in enumerate(frames))

    def loudness(self):
        """What is being heard now: Lukas while speaking, otherwise the microphone, which fades by itself."""
        clock, level = time.time(), 0.0
        while self.spoken and self.spoken[0][0] <= clock:
            when, value = self.spoken.popleft()
            if clock - when < 0.12:
                level = max(level, value)
        if self.state == "SPEAKING":
            return level
        self.level *= 0.85
        return self.level

    def expect(self, seconds, after=0.0):
        """An answer is being worked out: show thinking until it is spoken, or for this long at most."""
        self.think_from, self.think_to = time.monotonic() + after, time.monotonic() + seconds

    def tick(self):
        now = time.monotonic()
        dt, self.last = min(0.1, now - self.last), now
        self.state = self.real
        if self.real == "LISTENING":
            if self.think_from <= now < self.think_to:
                self.state = "THINKING"
            elif getattr(self.window, "_muted", False):
                self.state = "MUTED"
        k = min(1.0, dt * 5)
        ease = lambda a, b: a + (b - a) * k
        self.color = tuple(ease(a, b) for a, b in zip(self.color, COLORS[self.state]))
        self.size, self.spin = ease(self.size, SIZES[self.state]), ease(self.spin, SPIN[self.state])
        voice = min(1.0, self.loudness() * 1.6)
        calm = {"SPEAKING": 0.22 + voice, "THINKING": 0.5, "LISTENING": 0.15 + voice * 0.5}.get(self.state, 0.05)
        self.wave = self.wave + ((1.0 if self.opening else calm) - self.wave) * min(1.0, dt * 9)
        self.timer.setInterval(80 if self.state in ("CONNECTING", "MUTED") and not self.opening else 33)
        t = now + self.phase
        self.orb.step(dt, t)
        self.waves.step(dt, t)
