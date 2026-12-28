"""The settings pages open, show the truth, and never show a server's keys."""
import json
import os
import sys

import pytest
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QApplication, QListWidget, QWidget

from core import local_only, mcp
from memory import config_manager as cm


@pytest.fixture(scope="module", autouse=True)
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication(sys.argv[:1])


def test_pages_show_state_and_no_keys(tmp_path, monkeypatch):
    from actions import skills
    from gui.settings_pages import SettingsPages

    class Window(QWidget):
        _privacy_sig = pyqtSignal()
        _toggle_privacy = _open_audio_devices = lambda self: None

    monkeypatch.setattr(cm, "CONFIG_FILE", tmp_path / "c.json")
    monkeypatch.setattr(cm, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(mcp, "CONFIG", tmp_path / "mcp.json")
    monkeypatch.setattr(skills, "STORE", tmp_path / "skills.json")
    mcp.CONFIG.write_text(json.dumps({"mcpServers": {"notes": {"command": "npx", "env": {"KEY": "very-secret"}}}}))
    skills._save({"tidy": {"name": "Tidy", "steps": "1. look"}})
    window = Window()
    pages = SettingsPages(window)
    assert [pages.tabs.tabText(i) for i in range(4)] == ["Privacy", "Devices", "Skills", "Tool servers"]
    rows = [w.item(i).text() for w in pages.findChildren(QListWidget) for i in range(w.count())]
    assert "notes: npx" in rows and "Tidy" in rows and "very-secret" not in " ".join(rows)
    pages.skill_list.setCurrentRow(0)
    assert pages.steps.toPlainText() == "1. look"
    assert "OFF" in pages.mode.text()
    monkeypatch.setattr(local_only, "_on", True)
    window._privacy_sig.emit()
    assert "ON" in pages.mode.text() and pages.mode_button.text() == "Go back online"
