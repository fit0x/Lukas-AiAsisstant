"""Side panels fold and unfold, and floating mode comes back."""
import os
import sys

import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QLabel

from memory import config_manager as cm


@pytest.fixture(scope="module", autouse=True)
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication(sys.argv[:1])      # held by pytest, or Qt is torn down


def click(widget, y):
    widget.mousePressEvent(QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(20, y), QPointF(20, y),
                                       Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                       Qt.KeyboardModifier.NoModifier))


def test_header_click_folds_a_side_panel_and_is_remembered(tmp_path, monkeypatch):
    from gui.widgets import HoloPanel

    monkeypatch.setattr(cm, "CONFIG_FILE", tmp_path / "c.json")
    monkeypatch.setattr(cm, "CONFIG_DIR", tmp_path)
    panel = HoloPanel("TASKS")
    panel.set_side("left", 5)
    panel.body.addWidget(QLabel("content"))
    click(panel, 100)
    assert not panel.collapsed, "a click on the content folds nothing"
    click(panel, 10)
    assert panel.collapsed and panel.maximumHeight() == panel.HEADER + 6 and cm.load_api_keys()["ui_collapsed"] == [5]
    click(panel, 10)
    assert not panel.collapsed and panel.maximumHeight() > 1000 and cm.load_api_keys()["ui_collapsed"] == []
    drawer = HoloPanel("CONTROLS")
    click(drawer, 10)
    assert not drawer.collapsed, "pop-up drawers do not fold"


def test_the_floating_sphere_draws_and_opens_on_double_click():
    from gui.floating import FloatingOrb

    class Hud:
        speaking, muted, state = True, False, "SPEAKING"

    opened = []
    orb = FloatingOrb(Hud(), lambda: opened.append(True))
    orb.show()
    orb._tick()
    assert not orb.grab().isNull()
    orb.mouseDoubleClickEvent(None)
    assert opened
    orb.close()
