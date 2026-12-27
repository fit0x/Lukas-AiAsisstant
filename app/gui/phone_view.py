"""gui/phone_view.py — the phone's screen inside Lukas, worked with this mouse and keyboard.

It lies over the HUD (no window of its own). Frames are asked for one at a time,
so a slow link simply shows fewer of them. Every click and key here is the
user's own, sent straight to the phone.
"""
from __future__ import annotations

import base64
import queue
import threading
import time

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from gui.theme import C

BAR = 46                    # room for the buttons under the picture
SCALE = 10000               # positions travel as 0..10000 of the phone's screen


class PhoneView(QWidget):
    _frame = pyqtSignal(QImage)
    _status = pyqtSignal(str)
    closed = pyqtSignal()

    def __init__(self, parent: QWidget, link):
        super().__init__(parent)
        self._link = link
        self._image = QImage()
        self._message = "Connecting to your phone…"
        self._press = None
        self._wheeled = 0.0
        self._stop = threading.Event()
        self._inputs: queue.Queue = queue.Queue()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        bar = QHBoxLayout()
        bar.addStretch(1)
        for label, what in (("◀ Back", "back"), ("● Home", "home"), ("■ Recent", "recents"),
                            ("Alerts", "notifications"), ("Wake", "wake"), ("✕ Close", "")):
            b = QPushButton(label, self)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)        # keys keep going to the phone
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background: {C.PANEL}; color: {C.PRI}; border: 1px solid {C.BORDER_B};"
                f" border-radius: 6px; padding: 6px 12px; }} QPushButton:hover {{ background: {C.PRI_GHO}; }}")
            b.clicked.connect((lambda _=False, k=what: self._key(k)) if what else (lambda _=False: self.close_view()))
            bar.addWidget(b)
        bar.addStretch(1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 8)
        outer.addStretch(1)
        outer.addLayout(bar)

        self._frame.connect(self._show_frame)
        self._status.connect(self._show_status)
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.show()
        self.raise_()
        self.setFocus()
        threading.Thread(target=self._watch, daemon=True, name="phone-view").start()
        threading.Thread(target=self._send, daemon=True, name="phone-input").start()

    # ── talking to the phone (worker threads) ───────────────────────────────
    def _emit(self, signal, value) -> None:
        if not self._stop.is_set():
            try:
                signal.emit(value)
            except RuntimeError:                    # the widget is already gone
                pass

    def _watch(self) -> None:
        first = True
        while not self._stop.is_set():
            slow = self._link.relayed()
            began = time.monotonic()
            ok, out = self._link.call("view_frame",
                                      {"max": 360 if slow else 540, "q": 40 if slow else 55, "start": first}, 10)
            if ok and out == "":                    # nothing on the phone has moved
                wait = 1.5 if slow else 0.01
            elif ok:
                try:
                    image = QImage.fromData(base64.b64decode(out, validate=True))
                except ValueError:
                    image = QImage()
                if image.isNull():
                    self._emit(self._status, "Lukas on the phone needs updating: say \"connect my phone\".")
                    wait = 3.0
                else:
                    first = False
                    self._emit(self._frame, image)
                    wait = (1.5 if slow else 0.03) - (time.monotonic() - began)
            else:
                self._emit(self._status, out)
                if "Stopped on the phone" in out:
                    return
                wait = 2.0
            self._stop.wait(max(0.005, wait))

    def _send(self) -> None:
        held = None
        while not self._stop.is_set():
            try:
                item = held or self._inputs.get(timeout=0.3)
            except queue.Empty:
                continue
            held = None
            while item["kind"] == "text":           # letters typed meanwhile go together
                try:
                    more = self._inputs.get_nowait()
                except queue.Empty:
                    break
                if more["kind"] != "text":
                    held = more
                    break
                item = {"kind": "text", "text": item["text"] + more["text"]}
            ok, out = self._link.call("view_input", item, 10)
            if not ok:
                self._emit(self._status, out)

    # ── what the user sees ──────────────────────────────────────────────────
    def _show_frame(self, image: QImage) -> None:
        self._image, self._message = image, ""
        self.update()

    def _show_status(self, text: str) -> None:
        self._message = text
        self.update()

    def image_rect(self) -> QRectF:
        if self._image.isNull():
            return QRectF()
        room_w, room_h = self.width() - 12, self.height() - BAR - 16
        scale = max(0.01, min(room_w / self._image.width(), room_h / self._image.height()))
        w, h = self._image.width() * scale, self._image.height() * scale
        return QRectF((self.width() - w) / 2, 6 + (room_h - h) / 2, w, h)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C.BG))
        r = self.image_rect()
        if not r.isEmpty():
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(r, self._image)
            p.setPen(QPen(QColor(C.BORDER_B), 1))
            p.drawRect(r.adjusted(-1, -1, 1, 1))
        if self._message:
            box = QRectF(20, self.height() / 2 - 40, self.width() - 40, 80)
            p.fillRect(box, QColor(0, 0, 0, 190))
            p.setPen(QColor(C.TEXT))
            p.drawText(box.adjusted(8, 4, -8, -4),
                       int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap), self._message)
        p.end()

    # ── mouse and keyboard ──────────────────────────────────────────────────
    def _at(self, pos: QPointF, clamp: bool = False):
        r = self.image_rect()
        if r.isEmpty() or (not clamp and not r.contains(pos)):
            return None
        x = min(1.0, max(0.0, (pos.x() - r.x()) / r.width()))
        y = min(1.0, max(0.0, (pos.y() - r.y()) / r.height()))
        return round(x * SCALE), round(y * SCALE)

    def _key(self, name: str) -> None:
        self._inputs.put({"kind": "key", "key": name})

    def mousePressEvent(self, e):
        self.setFocus()
        e.accept()
        if e.button() == Qt.MouseButton.RightButton:
            self._key("back")
        elif e.button() == Qt.MouseButton.LeftButton:
            at = self._at(e.position())
            if at:
                self._press = (e.position(), at, time.monotonic())

    def mouseMoveEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        e.accept()
        if e.button() != Qt.MouseButton.LeftButton or not self._press:
            return
        start, at, when = self._press
        self._press = None
        held = time.monotonic() - when
        moved = (e.position() - start).manhattanLength()
        if moved < 10:
            self._inputs.put({"kind": "hold" if held > 0.55 else "tap", "x": at[0], "y": at[1]})
        else:
            end = self._at(e.position(), clamp=True)
            if end:
                self._inputs.put({"kind": "swipe", "x": at[0], "y": at[1], "x2": end[0], "y2": end[1],
                                  "ms": int(min(1500, max(100, held * 1000)))})

    def wheelEvent(self, e):
        e.accept()
        at = self._at(e.position())
        turn = e.angleDelta().y()
        if at and turn and time.monotonic() - self._wheeled > 0.35:
            self._wheeled = time.monotonic()
            d = 1500 if turn > 0 else -1500             # wheel up = drag down = see what is above
            self._inputs.put({"kind": "swipe", "x": at[0], "y": max(500, min(9500, 5000 - d)),
                              "x2": at[0], "y2": max(500, min(9500, 5000 + d)), "ms": 250})

    def event(self, e):
        # typing here must not trigger Lukas's shortcuts; F4, F11 and the other F keys still do
        if e.type() == QEvent.Type.ShortcutOverride and not Qt.Key.Key_F1 <= e.key() <= Qt.Key.Key_F35:
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        e.accept()
        key = e.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._key("enter")
        elif key == Qt.Key.Key_Backspace:
            self._key("backspace")
        elif key == Qt.Key.Key_Escape:
            self._key("back")
        elif key == Qt.Key.Key_V and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            text = QApplication.clipboard().text()[:2000]
            if text:
                self._inputs.put({"kind": "text", "text": text})
        elif e.text() and e.text().isprintable():
            self._inputs.put({"kind": "text", "text": e.text()})

    # ── closing ─────────────────────────────────────────────────────────────
    def eventFilter(self, obj, e):
        if obj is self.parent() and e.type() == QEvent.Type.Resize:
            self.setGeometry(self.parent().rect())
        return False

    def close_view(self) -> None:
        if self._stop.is_set():
            return
        self._stop.set()
        self.parent().removeEventFilter(self)
        self.hide()
        self.closed.emit()
        self.deleteLater()
