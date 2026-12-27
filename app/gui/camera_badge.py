"""gui/camera_badge.py — a red CAMERA ON mark above every window while the webcam is open."""
from __future__ import annotations

import sys
import time

from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPainter
from PyQt6.QtWidgets import QWidget

from gui.style import px_font

LINGER = 1.5            # a single snapshot is still seen


class CameraBadge(QWidget):
    state = pyqtSignal(bool)

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.resize(170, 34)
        self._since = 0.0
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.timeout.connect(self.hide)
        self.state.connect(self._set)

    def _set(self, on: bool) -> None:
        if on:
            self._hide.stop()
            self._since = time.monotonic()
            area = QGuiApplication.primaryScreen().availableGeometry()
            self.move(area.center().x() - self.width() // 2, area.top() + 8)
            self.show()
            if sys.platform == "win32":
                import ctypes
                user32 = ctypes.windll.user32
                hwnd = int(self.winId())
                user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | 0x80000 | 0x20 | 0x08000000 | 0x80)
            self.raise_()
        elif self.isVisible():
            self._hide.start(int(max(0.0, LINGER - (time.monotonic() - self._since)) * 1000))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(190, 20, 40, 235))
        p.drawRoundedRect(QRectF(self.rect()), 17, 17)
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QRectF(16, 11, 12, 12))
        p.setPen(QColor(255, 255, 255))
        p.setFont(px_font(14, spacing=1))
        p.drawText(QRectF(34, 0, self.width() - 40, self.height()), Qt.AlignmentFlag.AlignCenter, "CAMERA ON")
        p.end()
