"""gui/settings_pages.py — privacy, devices, skills and tool servers, each on its own page."""
from __future__ import annotations

import json

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPlainTextEdit,
                             QPushButton, QTabWidget, QVBoxLayout, QWidget)

from core import companion, local_only, mcp, phone_link
from core.watcher import watcher
from gui.theme import C
from memory.config_manager import get_input_device, get_output_device, load_api_keys, update_config


def _text(words: str) -> QLabel:
    label = QLabel(words)
    label.setWordWrap(True)
    return label


class SettingsPages(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self.setWindowTitle("Lukas settings")
        self.resize(620, 460)
        self.setStyleSheet(
            f"QDialog, QWidget {{ background: {C.BG}; color: {C.TEXT}; font-size: 13px; }}"
            f"QTabBar::tab {{ padding: 9px 18px; color: {C.TEXT_DIM}; }}"
            f"QTabBar::tab:selected {{ color: {C.PRI}; border-bottom: 2px solid {C.PRI}; }}"
            f"QTabWidget::pane, QListWidget, QPlainTextEdit {{ border: 1px solid {C.BORDER_B}; border-radius: 6px; }}"
            f"QPushButton {{ color: {C.PRI}; background: {C.PANEL}; border: 1px solid {C.BORDER_B}; border-radius: 6px; padding: 8px 14px; }}"
            f"QPushButton:hover, QPushButton:focus {{ border-color: {C.PRI}; }}")
        self.tabs = QTabWidget()
        for title, build in (("Privacy", self._privacy), ("Devices", self._devices), ("Skills", self._skills),
                             ("Tool servers", self._servers)):
            page = QWidget()
            build(QVBoxLayout(page))
            self.tabs.addTab(page, title)
        QVBoxLayout(self).addWidget(self.tabs)

    def _switch(self, layout, label: str, on: bool, change) -> QCheckBox:
        box = QCheckBox(label)
        box.setChecked(on)
        box.toggled.connect(change)
        layout.addWidget(box)
        return box

    def _button(self, layout, label: str, action) -> QPushButton:
        b = QPushButton(label)
        b.clicked.connect(lambda _=False: action())
        layout.addWidget(b)
        return b

    def _privacy(self, v) -> None:
        self.mode = _text("")
        v.addWidget(self.mode)
        self.mode_button = self._button(v, "", self._window._toggle_privacy)     # going online asks for confirmation
        self.refresh_mode()
        self._window._privacy_sig.connect(self.refresh_mode)

        def see(on):
            watcher.enabled = on
            update_config(watch_screen=on)

        saved = load_api_keys()
        self._switch(v, "Let Lukas see my screen", saved.get("watch_screen", True) is not False, see)
        self._switch(v, "Let him comment on what he sees", companion.enabled(), companion.set_enabled)
        self._switch(v, "Adapt to how I sound (from the next conversation)", bool(saved.get("mood_aware")),
                     lambda on: update_config(mood_aware=on))
        v.addWidget(_text("Keys are kept in the system's credential store. Passwords are never saved to memory."))
        v.addStretch()

    def refresh_mode(self) -> None:
        on = local_only.is_on()
        self.mode.setText("Local Only is ON. Speech, thinking and voice stay on this PC, and Lukas connects to nothing "
                          "else. Other programs keep their own internet access." if on else
                          "Local Only is OFF. What you say, and the screen if allowed below, goes to online AI services.")
        self.mode_button.setText("Go back online" if on else "Turn Local Only on")

    def _devices(self, v) -> None:
        v.addWidget(_text(f"Microphone: {get_input_device() or 'Windows default'}\n"
                          f"Speaker: {get_output_device() or 'Windows default'}"))
        self._button(v, "Change microphone or speaker", self._window._open_audio_devices)
        v.addWidget(_text("Phone: paired" if phone_link.STATE.is_file() else
                          "Phone: not paired. Say \"connect my phone\" to get a code."))
        v.addStretch()

    def _skills(self, v) -> None:
        from actions import skills
        v.addWidget(_text("Skills are steps you taught Lukas. Say \"learn a new skill\" to add one."))
        self.skill_list, self.steps = QListWidget(), QPlainTextEdit()
        self.steps.setReadOnly(True)
        data = skills.load()
        for key, skill in data.items():
            self.skill_list.addItem(skill["name"])
            self.skill_list.item(self.skill_list.count() - 1).setData(256, key)
        self.skill_list.currentItemChanged.connect(
            lambda item, _old: self.steps.setPlainText(data[item.data(256)]["steps"] if item else ""))
        row = QHBoxLayout()
        row.addWidget(self.skill_list)
        row.addWidget(self.steps, stretch=1)
        v.addLayout(row)

        def delete():
            item = self.skill_list.currentItem()
            if item and QMessageBox.question(self, "Delete skill", f"Delete '{item.text()}'? This cannot be undone."
                                             ) == QMessageBox.StandardButton.Yes:
                fresh = skills.load()
                fresh.pop(item.data(256), None)
                skills._save(fresh)
                self.skill_list.takeItem(self.skill_list.row(item))

        self._button(v, "Delete the selected skill", delete)

    def _servers(self, v) -> None:
        found = mcp.configured()
        v.addWidget(_text("Extra tools from MCP servers. Lukas asks on screen before using one."))
        listing = QListWidget()
        # the command only: a server's settings can hold its keys
        listing.addItems([f"{name}: {spec['command']}" for name, spec in found.items()] or ["None set up"])
        v.addWidget(listing)

        def edit():
            if not mcp.CONFIG.exists():
                from actions.mcp_tools import EXAMPLE
                mcp.CONFIG.parent.mkdir(parents=True, exist_ok=True)
                mcp.CONFIG.write_text(json.dumps(EXAMPLE, indent=2), encoding="utf-8")
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(mcp.CONFIG)))

        self._button(v, "Open the server list to edit", edit)
