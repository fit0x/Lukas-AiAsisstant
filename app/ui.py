"""ui.py — the entry point to the HUD.

Mark LVII moved the implementation into the gui/ package. This file keeps
JarvisUI — the object main.py builds and every plugin receives as `player` —
and re-exports every name ui.py has ever defined, so `from ui import X`
written against an older Mark still finds X here.
"""
from __future__ import annotations

import json
import math
import os
import platform
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

# Before any Qt import: Qt's video backend prints signed stream URLs otherwise.
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")

from PyQt6.QtWidgets import QApplication

from gui import hud as _gui_hud
from gui import metrics as _gui_metrics
from gui import overlays as _gui_overlays
from gui import providers_panel as _gui_providers_panel
from gui import theme as _gui_theme
from gui import widgets as _gui_widgets
from gui import window as _gui_window
from gui.window import MainWindow

# Compatibility: every top-level name the old single-file ui.py had.
for _mod in (_gui_theme, _gui_metrics, _gui_hud, _gui_widgets, _gui_overlays,
             _gui_providers_panel, _gui_window):
    for _name, _value in vars(_mod).items():
        if not _name.startswith("__") and _name not in globals():
            globals()[_name] = _value
del _mod, _name, _value


ICON = str(Path(__file__).resolve().parent / "config" / "lukas.ico")


class _RootShim:
    def __init__(self, app: QApplication):
        self._app = app
    def mainloop(self):
        self._app.exec()
    def protocol(self, *_):
        pass


def _auto_ui_scale() -> float:
    """A scale for the interface from the primary screen's usable height.

    The HUD's sizes were laid out on a 1080-pixel-tall screen. Windows only
    enlarges them when the user has raised display scaling, so on a 1440p
    monitor at 100% — and even at 125% — the panels came out small enough to be
    hard to read. Measured against 900 logical pixels rather than 1080 because
    the designed sizes were on the small side even there.

    Windows only, through calls that are not DPI-virtualised — so nothing about
    the process's DPI awareness is touched before Qt sets it. Elsewhere the
    system's own scaling is trusted and this returns 1."""
    if sys.platform != "win32":
        return 1.0
    try:
        import ctypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        hdc = user32.GetDC(0)
        try:
            physical_h = gdi32.GetDeviceCaps(hdc, 117)      # DESKTOPVERTRES
        finally:
            user32.ReleaseDC(0, hdc)
        percent = ctypes.windll.shcore.GetScaleFactorForDevice(0) or 100
        logical_h = physical_h * 100.0 / percent
    except Exception:
        return 1.0
    return max(1.0, min(2.0, round(logical_h / 900.0 * 20) / 20))


def _apply_ui_scale() -> None:
    """Set Qt's global scale factor. Must run before QApplication exists.

    `ui_scale` in config/api_keys.json overrides the automatic choice (0.5 to
    3); QT_SCALE_FACTOR set by the user is never overridden."""
    if QApplication.instance() is not None or os.environ.get("QT_SCALE_FACTOR"):
        return              # too late, or the user set it themselves
    try:
        from memory.config_manager import get_ui_scale
        scale = get_ui_scale() or _auto_ui_scale()
    except Exception:
        scale = _auto_ui_scale()
    if abs(scale - 1.0) > 0.01:
        os.environ["QT_SCALE_FACTOR"] = f"{scale:.2f}"


class JarvisUI:
    def __init__(self, face_path: str, size=None):
        _apply_ui_scale()
        if QApplication.instance() is None:              # needed for the built-in browser, set before the app exists
            from PyQt6.QtCore import QCoreApplication
            QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
        self._app = QApplication.instance() or QApplication(sys.argv)
        self._app.setStyle("Fusion")
        self._win = MainWindow(face_path)
        self.root = _RootShim(self._app)
        from PyQt6.QtGui import QIcon
        self._app.setWindowIcon(QIcon(ICON))
        try:                            # its own taskbar button and icon, not Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Lukas.Assistant")
        except Exception:
            pass
        from gui.orb import Presence
        from memory.config_manager import load_api_keys
        self._presence = Presence(self._win)
        self._win._state_sig.connect(self._presence.set_state)
        self._presence.show(load_api_keys().get("show_orb", True) is not False)
        self._tray()
        if "--background" not in sys.argv:
            self._win.show()

    def _tray(self):
        """Closing the window keeps Lukas running next to the clock."""
        from PyQt6.QtCore import QObject, pyqtSignal
        from PyQt6.QtGui import QIcon
        from PyQt6.QtWidgets import QMenu, QSystemTrayIcon
        win, app = self._win, self._app

        class _Relay(QObject):          # the skills run on other threads
            up, note = pyqtSignal(), pyqtSignal(str)
        self._relay = _Relay()
        self._relay.up.connect(self._raise)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._icon = None
            return
        app.setQuitOnLastWindowClosed(False)
        icon = self._icon = QSystemTrayIcon(QIcon(ICON), app)
        icon.setToolTip("Lukas")
        menu = self._menu = QMenu()
        menu.addAction("Open Lukas", self._raise)
        menu.addAction("Connections", win._open_connections)
        menu.addAction("Microphone on / off", win._toggle_mute)
        orb = menu.addAction("Show the orb on screen")
        orb.setCheckable(True)
        orb.setChecked(self._presence.timer.isActive())

        def toggle(on):
            from memory.config_manager import update_config
            self._presence.show(on)
            update_config(show_orb=bool(on))
        orb.toggled.connect(toggle)
        from core.watcher import watcher
        from memory.config_manager import load_api_keys, update_config
        stop = menu.addAction("Stop talking when I speak")
        stop.setCheckable(True)
        stop.setChecked(load_api_keys().get("voice_interrupt") is True)

        def interrupting(on):
            update_config(voice_interrupt=bool(on))
            getattr(self, "set_voice_interrupt", lambda _on: None)(on)
        stop.toggled.connect(interrupting)
        eyes = menu.addAction("Let Lukas see my screen")
        eyes.setCheckable(True)
        eyes.setChecked(load_api_keys().get("watch_screen", True) is not False)

        def see(on):
            watcher.enabled = bool(on)
            update_config(watch_screen=bool(on))
        eyes.toggled.connect(see)
        menu.aboutToShow.connect(lambda: eyes.setChecked(watcher.enabled))      # it is on the Privacy page too
        menu.addSeparator()
        menu.addAction("Quit Lukas", app.quit)
        icon.setContextMenu(menu)
        icon.activated.connect(lambda why: self._raise() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        self._relay.note.connect(lambda t: icon.showMessage("Lukas", t))
        icon.show()
        told = []

        def closing(event):
            event.ignore()
            win.hide()
            if not told:
                told.append(1)
                icon.showMessage("Lukas is still running", "Click the icon to open it, or right-click to quit.")
        win.closeEvent = closing

    def _raise(self):
        w = self._win
        w.showMaximized() if w.isMaximized() else (w.showNormal() if w.isMinimized() else w.show())
        w.raise_()
        w.activateWindow()

    def bring_up(self):
        """Thread-safe: show the window, for example because something needs confirming."""
        self._relay.up.emit()

    def notify(self, text):
        """Thread-safe: a small message next to the clock."""
        self._relay.note.emit(str(text)[:250])

    @property
    def muted(self) -> bool:
        return self._win._muted

    @muted.setter
    def muted(self, v: bool):
        if v != self._win._muted:
            self._win._toggle_mute()

    @property
    def current_file(self) -> str | None:
        return self._win._drop_zone.current_file()

    @property
    def on_text_command(self):
        return self._win.on_text_command

    @on_text_command.setter
    def on_text_command(self, cb):
        self._win.on_text_command = cb

    @property
    def on_remote_clicked(self):
        return self._win.on_remote_clicked

    @on_remote_clicked.setter
    def on_remote_clicked(self, cb):
        self._win.on_remote_clicked = cb

    @property
    def on_interrupt(self):
        return self._win.on_interrupt

    @on_interrupt.setter
    def on_interrupt(self, cb):
        self._win.on_interrupt = cb

    @property
    def on_voice_change(self):
        return self._win.on_voice_change

    @on_voice_change.setter
    def on_voice_change(self, cb):
        self._win.on_voice_change = cb

    @property
    def on_audio_device_change(self):
        return self._win.on_audio_device_change

    @on_audio_device_change.setter
    def on_audio_device_change(self, cb):
        self._win.on_audio_device_change = cb

    def show_confirm(self, title: str, detail: str) -> None:
        """Thread-safe: raise the irreversible-action gate. Called from action
        handlers running in executor threads, so it goes through a signal."""
        self._win._confirm_sig.emit(str(title)[:120], str(detail)[:300])

    def hide_confirm(self) -> None:
        """Thread-safe: take the gate down."""
        self._win._confirm_hide_sig.emit()

    @property
    def get_plugins(self):
        return self._win.get_plugins

    @get_plugins.setter
    def get_plugins(self, cb):
        self._win.get_plugins = cb

    @property
    def get_plugin_settings(self):
        return self._win.get_plugin_settings

    @get_plugin_settings.setter
    def get_plugin_settings(self, cb):
        self._win.get_plugin_settings = cb

    def set_audio_level(self, level: float) -> None:
        """Thread-safe: feed a 0.0–1.0 live audio level to the HUD waveform.
        Called from the audio threads; a plain float store is atomic under the
        GIL, so no signal/lock is needed for this cosmetic value."""
        try:
            self._win.hud.set_audio_level(level)
            self._presence.level = float(level)
        except Exception:
            pass

    def glance(self, dx: float, dy: float, hold: float = 1.1) -> None:
        """Ask the avatar to look somewhere for a moment (see HoloAvatar.glance)."""
        try:
            self._win.hud.glance(dx, dy, hold)
        except Exception:
            pass

    @property
    def ptt_hold(self):
        return self._win.ptt_hold

    @ptt_hold.setter
    def ptt_hold(self, cb):
        self._win.ptt_hold = cb

    @property
    def on_push_to_talk(self):
        return self._win.on_push_to_talk

    @on_push_to_talk.setter
    def on_push_to_talk(self, cb):
        self._win.on_push_to_talk = cb

    def push_visemes(self, frames, hop: float, at: float) -> None:
        """Thread-safe: post a schedule of (level, openness, width) mouth frames
        for LUKAS's own speech. `at` is the wall-clock time the batch begins to
        sound, not the time of the call. See HudCanvas.push_visemes()."""
        self._presence.voice(frames, hop, at)
        try:
            self._win.hud.push_visemes(frames, hop, at)
        except Exception:
            pass

    def notify_phone_connected(self) -> None:
        self._win.notify_phone_connected()

    def expect_answer(self, seconds: float, after: float = 0.0) -> None:
        """The user finished asking: the orb shows thinking until the answer is spoken."""
        self._presence.expect(seconds, after)

    def set_state(self, state: str):
        self._win._state_sig.emit(state)

    # ── Planet mode (the globe) — thread-safe ────────────────────────────
    def planet_open(self) -> None:
        self._win._planet_open_sig.emit()

    def planet_close(self) -> None:
        self._win._planet_close_sig.emit()

    def planet_go(self, lat: float, lng: float, zoom: float = 6.0, name: str = "") -> None:
        self._win._planet_go_sig.emit(float(lat), float(lng), float(zoom), str(name))

    def planet_zoom(self, factor: float) -> None:
        self._win._planet_zoom_sig.emit(float(factor))

    def stage(self, cmd: str, arg: str = "", enter: bool = False, timeout: float = 20.0):
        """Show or drive something inside the window, from any thread. Returns (ok, text)."""
        import threading
        job = {"cmd": cmd, "arg": arg, "enter": enter, "done": threading.Event(), "ok": False, "out": "the window did not answer"}
        self._win._stage_sig.emit(job)
        job["done"].wait(timeout)
        return job["ok"], job["out"]

    def eleven_setup(self) -> None:
        self._win._eleven_sig.emit()

    def gesture(self, name: str, x: float = 0.0, y: float = 0.0) -> None:
        self._win._gesture_sig.emit(str(name), float(x), float(y))

    def notify(self, text: str) -> None:
        """A tray balloon, seen even when the window is hidden."""
        relay = getattr(self, "_relay", None)
        if relay is not None:
            relay.note.emit(str(text))

    def highlight(self, x, y, w, h, text: str) -> None:
        self._win._highlight_sig.emit(int(x), int(y), int(w), int(h), str(text))

    def planet_style(self, style: str) -> None:
        self._win._planet_style_sig.emit(str(style))

    def phone_view(self, on: bool) -> None:
        self._win._phone_view_sig.emit(bool(on))

    def write_log(self, text: str):
        self._win._log_sig.emit(text)

    def wait_for_api_key(self):
        while not self._win._ready:
            time.sleep(0.1)

    def show_content(self, title: str, text: str):
        """Thread-safe: display content in the panel below the HUD."""
        self._win._content_sig.emit(title[:48], text[:4000])

    def show_code_job(self, job: dict) -> None:
        """Thread-safe: draw the coding agent's live progress in the panel."""
        self._win._codejob_sig.emit(dict(job))

    def show_quiz(self, topic: str, questions, grade=None) -> None:
        """Thread-safe: put an interactive quiz on the board.

        `grade(question, given)` decides each answer — the plugin supplies it so
        the marking rules live with the questions rather than being duplicated
        here. Returning None from it means "LUKAS should judge this one", which
        is how open answers and near-miss gap-fills are handled.

        Returns immediately: the user answers at their own pace and the finished
        result is delivered back through on_text_command.
        """
        self._win._quiz_sig.emit(str(topic or ""), list(questions or []), grade)

    def hide_quiz(self) -> None:
        """Thread-safe: clear any quiz currently on the board."""
        self._win._quiz_hide_sig.emit()

    def show_review(self, title: str, summary: str, findings, unclear=None) -> None:
        """Thread-safe: lay a document review into the panel below the HUD.

        `findings` is a list of {heading, detail, severity, quote, suggestion};
        severity is one of 'serious' / 'caution' / 'note' and decides colour and
        order here, so the caller supplies no styling of its own.
        """
        self._win._review_sig.emit(str(title or ""), str(summary or ""),
                                   list(findings or []), list(unclear or []))

    def prompt_reconfig(self):
        """Thread-safe: show the API key setup overlay (e.g. after an auth error)."""
        self._win._ready = False
        self._win._reconfig_sig.emit()

    def show_camera_frame(self, img_bytes: bytes):
        """Thread-safe: show a webcam frame in the small overlay (screen captures)."""
        self._win._camera_sig.emit(img_bytes)

    def show_video(self, source: str, title: str = "", muted: bool = True,
                   audio_source: str = "") -> None:
        """Thread-safe: play a video where the avatar normally is.

        `source` is a local path or a direct media URL. `audio_source` is for
        the case where the sound arrives as its own stream — YouTube serves no
        combined format any more — and when it is given the two are played
        together and kept in step.

        Muted by default, and that is a decision rather than a default: a
        soundtrack talking over LUKAS is the one way this could make the
        assistant worse. The user turns sound on from the header button or by
        asking, and closes it the same two ways.
        """
        self._win._video_open_sig.emit(str(source or ""), str(title or ""),
                                       bool(muted), str(audio_source or ""))

    def show_image(self, path: str, title: str = "") -> None:
        """Thread-safe: put a still picture where the avatar normally is.

        The same surface the video uses, so a picture, a video and the live
        camera can never be on screen at once — and `stop_video()` closes a
        picture too, which is why "close it" needed nothing new.

        `generate_image` has been calling this method by name since it was
        written, against the possibility that it would one day exist. It does
        now, so a picture LUKAS draws appears on the HUD instead of only in a
        folder.
        """
        self._win._image_open_sig.emit(str(path or ""), str(title or ""))

    def stop_video(self) -> None:
        """Thread-safe: close the video and give the HUD back to the avatar."""
        self._win._video_close_sig.emit()

    def set_video_muted(self, muted: bool) -> None:
        """Thread-safe: silence or unsilence whatever is playing."""
        self._win._video_mute_sig.emit(bool(muted))

    def video_is_playing(self) -> bool:
        return bool(self._win.video_is_playing())

    def seek_video(self, seconds: float, relative: bool = True) -> None:
        """Thread-safe: move the video on the display — by `seconds` (negative is
        back) when relative, or to `seconds` from the start."""
        self._win._video_seek_sig.emit(float(seconds), bool(relative))

    def pause_video(self, paused: bool = True) -> None:
        """Thread-safe: pause or resume the video on the display."""
        self._win._video_pause_sig.emit(bool(paused))

    def video_state(self) -> dict:
        """kind ('video' | 'image' | ''), position, duration (seconds), paused."""
        try:
            return dict(self._win.video_state())
        except Exception:
            return {}

    def start_camera_stream(self) -> None:
        """Thread-safe: start live camera feed in the full HUD area."""
        self._win.start_camera_stream()

    def stop_camera_stream(self) -> None:
        """Thread-safe: stop the live camera feed."""
        self._win.stop_camera_stream()

    @property
    def assistant_name(self) -> str:
        return self._win._assistant_name

    def start_speaking(self):
        self.set_state("SPEAKING")

    def stop_speaking(self):
        if not self.muted:
            self.set_state("LISTENING")