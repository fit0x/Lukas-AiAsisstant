"""Floating mode: only the sphere, small, on top of other windows. Drag to move, double-click to bring Lukas back."""
from __future__ import annotations

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QGuiApplication, QPainter
from PyQt6.QtWidgets import QWidget

from gui.sphere import Sphere
from gui.theme import C, qcol

SIZE = 170


class FloatingOrb(QWidget):
    def __init__(self, hud, restore):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(SIZE, SIZE)
        self.setToolTip("Lukas. Drag to move, double-click to open.")
        self.setAccessibleName("Lukas, floating")
        self._hud, self._restore, self._grab = hud, restore, QPoint()
        self._sphere = Sphere(points=420)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - SIZE - 24, area.bottom() - SIZE - 24)

    def showEvent(self, e):
        self._timer.start(40)
        super().showEvent(e)

    def hideEvent(self, e):
        self._timer.stop()                  # nothing is drawn while it is not there
        super().hideEvent(e)

    def _tick(self):
        self._sphere.step(0.04, 0.0, self._hud.speaking, self._hud.state in ("THINKING", "PROCESSING"))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._sphere.paint(p, SIZE / 2, SIZE / 2, SIZE * 0.30, qcol(C.RED if self._hud.muted else C.PRI), qcol(C.PRI))

    def mousePressEvent(self, e):
        self._grab = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._grab)

    def mouseDoubleClickEvent(self, _):
        self._restore()
