"""gui/eleven_dialog.py — the one place the ElevenLabs key is typed: on this PC, into a hidden box."""
from __future__ import annotations

import threading

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from core import eleven_voice
from gui.theme import C


class ElevenDialog(QDialog):
    listed = pyqtSignal(object, str)        # voices, error

    def __init__(self, parent=None, engine=None, save=None):
        super().__init__(parent)
        from memory.config_manager import save_provider_config
        self._save = save or save_provider_config
        self._engine = engine or self._make_engine
        self.setWindowTitle("ElevenLabs voice")
        self.setMinimumWidth(460)
        self.setStyleSheet(
            f"QDialog {{ background: {C.BG}; }} QLabel {{ color: {C.TEXT}; }}"
            f"QLineEdit, QComboBox {{ background: {C.PANEL}; color: {C.TEXT}; border: 1px solid {C.BORDER_B}; border-radius: 6px; padding: 6px; }}"
            f"QPushButton {{ color: {C.PRI}; background: {C.PANEL}; border: 1px solid {C.BORDER_B}; border-radius: 6px; padding: 7px 14px; }}"
            f"QPushButton:hover {{ border-color: {C.PRI}; }}")
        saved = eleven_voice.settings()
        v = QVBoxLayout(self)
        note = QLabel("Get a key at elevenlabs.io, under your profile, then API keys. Lukas's replies are sent to "
                      "ElevenLabs to be spoken. The free plan cannot use Voice Library voices.")
        note.setWordWrap(True)
        v.addWidget(note)
        self.key = QLineEdit(saved.get("api_key", ""))
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("API key")
        v.addWidget(self.key)
        row = QHBoxLayout()
        self.voices = QComboBox()
        self.voices.setPlaceholderText("Press Load to see your voices")
        if saved.get("voice_id"):
            self.voices.addItem(saved.get("voice_name") or saved["voice_id"], saved["voice_id"])
        row.addWidget(self.voices, stretch=1)
        self.load_b = QPushButton("Load my voices")
        self.load_b.clicked.connect(self.load)
        row.addWidget(self.load_b)
        v.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch()
        for label, action in (("Use Google's voice", self.turn_off), ("Use this voice", self.use)):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, a=action: a())
            row.addWidget(b)
        v.addLayout(row)
        self.listed.connect(self._show_voices)

    def _make_engine(self, key: str):
        from providers.tts_elevenlabs import ElevenLabsTTS
        return ElevenLabsTTS({"api_key": key})

    def load(self) -> None:
        key = self.key.text().strip()
        if not key:
            self.status.setText("Type the key first.")
            return
        self.status.setText("Asking ElevenLabs…")
        self.load_b.setEnabled(False)

        def work():
            try:
                found, error = self._engine(key).voices(), ""
            except Exception as e:
                found, error = [], str(e)[:200]
            try:
                self.listed.emit(found, error)
            except RuntimeError:                    # closed meanwhile
                pass

        threading.Thread(target=work, daemon=True, name="eleven-voices").start()

    def _show_voices(self, found, error: str) -> None:
        self.load_b.setEnabled(True)
        if error or not found:
            self.status.setText(f"That did not work: {error or 'no voices on this account'}")
            return
        chosen = self.voices.currentData()
        self.voices.clear()
        for voice_id, name in found:
            self.voices.addItem(name, voice_id)
        at = self.voices.findData(chosen)
        self.voices.setCurrentIndex(at if at >= 0 else 0)
        self.status.setText(f"{len(found)} voices. Pick one, then Use this voice.")

    def use(self) -> None:
        key, voice = self.key.text().strip(), self.voices.currentData()
        if not key or not voice:
            self.status.setText("A key and a voice are both needed.")
            return
        self._save("elevenlabs", {"api_key": key, "voice_id": voice, "voice_name": self.voices.currentText()})
        eleven_voice.set_enabled(True)
        self.status.setText("Saved. He uses this voice from his next reply.")

    def turn_off(self) -> None:
        eleven_voice.set_enabled(False)
        self.status.setText("Back to the normal voice.")
