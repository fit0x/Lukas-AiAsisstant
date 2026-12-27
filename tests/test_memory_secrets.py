"""Passwords are not remembered, not sent to a model, and nothing else is lost."""
from memory import memory_manager as mm


def test_secrets_are_refused_and_withheld_but_left_on_disk(monkeypatch):
    store = {"notes": {"gmail_password": {"value": "hunter2hunter2"}, "favourite_game": {"value": "chess"}},
             "identity": {"name": {"value": "Sam"}}}
    saved = []
    monkeypatch.setattr(mm, "load_memory", lambda: {k: dict(v) for k, v in store.items()})
    monkeypatch.setattr(mm, "save_memory", saved.append)
    mm.update_memory({"notes": {"wifi_password": {"value": "letmein123"}}})
    mm.update_memory({"notes": {"server": {"value": "AIza" + "x" * 35}}})
    assert saved == [] and "Not saved" in mm.remember("bankPin", "4821")
    mm.update_memory({"notes": {"pinned_project": {"value": "the bot"}, "secretary": {"value": "Ann"}}})
    assert saved[-1]["notes"]["pinned_project"]["value"] == "the bot" and saved[-1]["notes"]["secretary"]
    assert saved[-1]["notes"]["gmail_password"], "what is already stored is not deleted behind the user's back"
    prompt = mm.format_memory_for_prompt(store)
    assert "hunter2hunter2" not in prompt and "gmail" not in prompt.lower() and "chess" in prompt and "Sam" in prompt
