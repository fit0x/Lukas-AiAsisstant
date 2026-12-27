"""gui/sphere.py — the AI sphere: a turning shell of light that swells with the voice.

Software painting only. The points are placed once; each frame numpy turns and
projects them and QPainter draws them in a few brightness bands, so a frame
costs a handful of draw calls however many points there are.
"""
from __future__ import annotations

import math

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient

POINTS = 900
BANDS = 4                       # brightness steps from the far side to the near side
SPRITE = 256                    # the soft glows are painted once at this size and then only stretched


def _fade(colour: QColor, alpha: float) -> QColor:
    c = QColor(colour)
    c.setAlpha(max(0, min(255, int(alpha))))
    return c


def _polygon(xy: np.ndarray) -> QPolygonF:
    poly = QPolygonF()
    poly.fill(QPointF(), len(xy))
    if len(xy):
        ptr = poly.data()
        ptr.setsize(16 * len(xy))
        np.frombuffer(ptr, dtype=np.float64)[:] = xy.ravel()
    return poly


class Sphere:
    REACH = 1.5                 # how far the glow goes, in sphere radii

    def __init__(self, points: int = POINTS):
        i = np.arange(points) + 0.5
        lat = np.arccos(1 - 2 * i / points)                 # evenly spread (a Fibonacci spiral)
        lon = math.pi * (1 + 5 ** 0.5) * i
        self.base = np.stack([np.sin(lat) * np.cos(lon), np.cos(lat), np.sin(lat) * np.sin(lon)], axis=1)
        self.phase = np.random.default_rng(7).uniform(0, 2 * math.pi, points)
        self.turn, self.time, self.level, self.speed = 0.0, 0.0, 0.0, 0.25
        self._sprites: dict = {}

    def _glow(self, key: str, main: QColor, accent: QColor) -> QPixmap:
        """The halo or the core as a picture, made once per colour."""
        name = (key, main.rgb(), accent.rgb())
        sprite = self._sprites.get(name)
        if sprite is None:
            if len(self._sprites) > 24:
                self._sprites.clear()
            sprite = QPixmap(SPRITE, SPRITE)
            sprite.fill(Qt.GlobalColor.transparent)
            half = SPRITE / 2
            q = QPainter(sprite)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            if key == "halo":
                g = QRadialGradient(QPointF(half, half), half)
                g.setColorAt(0.0, _fade(accent, 110))
                g.setColorAt(0.55, _fade(main, 48))
                g.setColorAt(1.0, _fade(main, 0))
            else:
                g = QRadialGradient(QPointF(half, half), half, QPointF(half * 0.87, half * 0.84))
                g.setColorAt(0.0, QColor(255, 255, 255, 235))
                g.setColorAt(0.22, _fade(accent, 215))
                g.setColorAt(0.60, _fade(main, 80))
                g.setColorAt(1.0, _fade(main, 0))
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QBrush(g))
            q.drawEllipse(QPointF(half, half), half, half)
            q.end()
            self._sprites[name] = sprite
        return sprite

    def step(self, dt: float, level: float = 0.0, speaking: bool = False, thinking: bool = False) -> None:
        dt = min(0.1, max(0.0, dt))
        wanted = 1.4 if thinking else 0.7 if speaking else 0.22
        self.speed += (wanted - self.speed) * min(1.0, dt * 4)
        self.level += (max(0.0, min(1.0, level)) - self.level) * min(1.0, dt * 14)
        self.turn = (self.turn + self.speed * dt) % (2 * math.pi)
        self.time += dt

    def points(self, cx: float, cy: float, r: float):
        """Screen positions and depth (-1 far, 1 near) of every point."""
        ripple = 1.0 + (0.025 + 0.20 * self.level) * np.sin(self.phase + self.time * 2.6 + self.base[:, 1] * 6.0)
        x, y, z = (self.base * ripple[:, None]).T
        c, s = math.cos(self.turn), math.sin(self.turn)
        x, z = x * c + z * s, z * c - x * s
        tilt = 0.38
        y, z = y * math.cos(tilt) - z * math.sin(tilt), y * math.sin(tilt) + z * math.cos(tilt)
        near = 1.0 + 0.16 * z                                 # a little perspective
        return np.stack([cx + x * r * near, cy - y * r * near], axis=1), z

    def paint(self, p: QPainter, cx: float, cy: float, r: float, main: QColor, accent: QColor) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = QPointF(cx, cy)
        breathe = 1.0 + 0.02 * math.sin(self.time * 1.7) + 0.07 * self.level
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        def stamp(key: str, radius: float, strength: float):
            p.setOpacity(min(1.0, strength))
            sprite = self._glow(key, main, accent)
            p.drawPixmap(QRectF(cx - radius, cy - radius, 2 * radius, 2 * radius), sprite, QRectF(sprite.rect()))
            p.setOpacity(1.0)

        stamp("halo", r * self.REACH, 0.65 + 0.6 * self.level)

        xy, depth = self.points(cx, cy, r * breathe)
        band = np.clip(((depth + 1.0) / 2.0 * BANDS).astype(int), 0, BANDS - 1)
        for b in range(BANDS):
            if b == BANDS // 2:                              # the core sits between the far and near sides
                stamp("core", r * 0.62 * breathe, 1.0)
            pen = QPen(_fade(main if b < BANDS - 1 else accent, 55 + b * 62), max(1.4, r * (0.008 + 0.004 * b)))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawPoints(_polygon(xy[band == b]))

        p.setBrush(Qt.BrushStyle.NoBrush)
        for k, (size, tilt, rate) in enumerate(((1.20, 0.30, 0.9), (1.32, 0.16, -0.6))):
            p.save()
            p.translate(centre)
            p.rotate(math.degrees(self.time * rate * 0.25) + k * 58)
            box = QRectF(-r * size, -r * size * tilt, 2 * r * size, 2 * r * size * tilt)
            p.setPen(QPen(_fade(main, 55), 1.0))
            p.drawEllipse(box)
            p.setPen(QPen(_fade(accent, 210), 2.0))
            p.drawArc(box, int((self.time * rate * 90 % 360) * 16), 55 * 16)
            p.restore()
        p.restore()
