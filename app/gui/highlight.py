"""gui/highlight.py — a box, an arrow and a caption drawn over whatever is on screen.

Click-through: the user presses the real button under it. It goes away when they
do, or by itself, and is left out of screen captures.
"""
from __future__ import annotations

import math
import sys
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget

from gui.style import px_font
from gui.theme import C

SHOW_FOR = 25.0


class Highlight(QWidget):
    point = pyqtSignal(int, int, int, int, str)       # screen pixels; an empty caption clears
    pressed = pyqtSignal(str)                         # the user clicked the highlighted thing

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.box = QRectF()
        self.text = ""
        self._pixels = (0, 0, 0, 0)
        self._since = 0.0
        self._down = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.point.connect(self._show)

    def _show(self, x: int, y: int, w: int, h: int, text: str) -> None:
        if not text or w <= 0 or h <= 0:
            return self._clear()
        screen = QGuiApplication.primaryScreen()
        ratio = screen.devicePixelRatio()
        self.setGeometry(screen.geometry())
        self._pixels = (x, y, w, h)
        self.box = QRectF(x / ratio, y / ratio, w / ratio, h / ratio).adjusted(-6, -6, 6, 6)
        self.text, self._since, self._down = text, time.monotonic(), True
        self.show()
        if sys.platform == "win32":
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = int(self.winId())
            style = user32.GetWindowLongW(hwnd, -20)
            user32.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x08000000 | 0x80)
            user32.SetWindowDisplayAffinity(hwnd, 0x11)          # not in screen captures
        self.raise_()
        self.update()
        self._timer.start(40)

    def _clear(self) -> None:
        self._timer.stop()
        self.hide()

    def _tick(self) -> None:
        if time.monotonic() - self._since > SHOW_FOR:
            return self._clear()
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            down = bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
            if down and not self._down:
                at = wintypes.POINT()
                ctypes.windll.user32.GetCursorPos(ctypes.byref(at))
                x, y, w, h = self._pixels
                if x - 8 <= at.x <= x + w + 8 and y - 8 <= at.y <= y + h + 8:
                    text = self.text
                    self._clear()
                    self.pressed.emit(text)
                    return
            self._down = down
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pulse = 0.5 + 0.5 * math.sin((time.monotonic() - self._since) * 5)
        colour = QColor(C.ACC)
        glow = QColor(colour)
        glow.setAlpha(int(60 + 90 * pulse))
        p.setPen(QPen(glow, 8 + 4 * pulse))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(self.box, 10, 10)
        p.setPen(QPen(colour, 3))
        p.drawRoundedRect(self.box, 10, 10)

        p.setFont(px_font(16))
        width = min(420, p.fontMetrics().horizontalAdvance(self.text) + 30)
        below = self.box.bottom() + 130 < self.height()
        left = max(12, min(self.width() - width - 12, self.box.center().x() + 60))
        if left < self.box.right() and self.box.center().x() > self.width() / 2:
            left = max(12, self.box.center().x() - 60 - width)
        tag = QRectF(left, self.box.bottom() + 70 if below else self.box.top() - 110, width, 40)
        start = QPointF(tag.center().x(), tag.top() if below else tag.bottom())
        end = QPointF(self.box.center().x(), self.box.bottom() + 8 if below else self.box.top() - 8)
        path = QPainterPath(start)
        path.quadTo(QPointF(end.x(), start.y()), end)
        p.setPen(QPen(colour, 4))
        p.drawPath(path)
        near = path.pointAtPercent(0.92)
        angle = math.atan2(end.y() - near.y(), end.x() - near.x())
        head = QPolygonF([end] + [QPointF(end.x() - 16 * math.cos(angle + d), end.y() - 16 * math.sin(angle + d))
                                  for d in (-0.45, 0.45)])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(colour)
        p.drawPolygon(head)
        p.setBrush(QColor(4, 14, 26, 240))
        p.setPen(QPen(colour, 2))
        p.drawRoundedRect(tag, 10, 10)
        p.setPen(QColor(255, 255, 255))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, self.text)
        p.end()
