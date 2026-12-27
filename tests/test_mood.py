"""Mood-aware replies are off until the user turns them on."""
from actions import mood_mode
from memory import config_manager as cm


def test_off_by_default_and_switchable(tmp_path, monkeypatch):
    monkeypatch.setattr(cm, "CONFIG_FILE", tmp_path / "c.json")
    monkeypatch.setattr(cm, "CONFIG_DIR", tmp_path)
    assert mood_mode.guide() == ""
    mood_mode.mood_mode({"action": "on"})
    assert "MOOD" in mood_mode.guide()
    mood_mode.mood_mode({"action": "off"})
    assert mood_mode.guide() == ""
