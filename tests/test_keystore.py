"""Keys move into the credential store and every reader still gets them."""
import json

from core import keystore
from memory import config_manager as cm


def settings(tmp_path, monkeypatch, data):
    path = tmp_path / "api_keys.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(cm, "CONFIG_FILE", path)
    monkeypatch.setattr(cm, "CONFIG_DIR", tmp_path)
    return path


DATA = {"gemini_api_key": "AIza-test-key-0001", "assistant_name": "Lukas", "max_tokens": "900",
        "providers": {"creds": {"elevenlabs": {"api_key": "sk_test_2", "voice_id": "abc"}}}}


def test_migration_takes_the_keys_out_of_the_file_and_reads_them_back(tmp_path, monkeypatch, credential_store):
    path = settings(tmp_path, monkeypatch, DATA)
    assert keystore.migrate(path) == 2 and keystore.migrate(path) == 0
    text = path.read_text(encoding="utf-8")
    assert "AIza-test-key-0001" not in text and "sk_test_2" not in text and keystore.MARK in text
    assert json.loads(text)["max_tokens"] == "900" and len(credential_store.entries) == 2
    assert keystore.read_config(path) == DATA and cm.load_api_keys() == DATA
    assert cm.get_provider_config("elevenlabs")["api_key"] == "sk_test_2"


def test_saving_settings_never_writes_a_key(tmp_path, monkeypatch):
    path = settings(tmp_path, monkeypatch, DATA)
    keystore.migrate(path)
    cm.update_config(assistant_name="Jarvis")
    cm.save_api_keys("AIza-new-key-0002")
    cm.save_provider_config("elevenlabs", {"voice_id": "zzz"})
    text = path.read_text(encoding="utf-8")
    assert "AIza-new" not in text and "sk_test_2" not in text
    now = cm.load_api_keys()
    assert now["gemini_api_key"] == "AIza-new-key-0002" and now["assistant_name"] == "Jarvis"
    assert cm.get_provider_config("elevenlabs") == {"api_key": "sk_test_2", "voice_id": "zzz"}


def test_without_a_credential_store_nothing_is_changed(tmp_path, monkeypatch):
    path = settings(tmp_path, monkeypatch, DATA)
    monkeypatch.setattr(keystore, "_backend", False)
    assert keystore.migrate(path) == 0 and "AIza-test-key-0001" in path.read_text(encoding="utf-8")


def test_a_store_that_fails_loses_nothing(tmp_path, monkeypatch, credential_store):
    path = settings(tmp_path, monkeypatch, DATA)

    def broken(*a):
        raise OSError("locked")

    monkeypatch.setattr(credential_store, "set_password", broken)
    assert keystore.migrate(path) == 0 and keystore.read_config(path) == DATA     # stayed in the file
    monkeypatch.undo()
    monkeypatch.setattr(keystore, "_backend", credential_store)
    monkeypatch.setattr(cm, "CONFIG_FILE", path)
    keystore.migrate(path)
    keystore._cache.clear()
    monkeypatch.setattr(credential_store, "get_password", broken)
    cm.update_config(assistant_name="Still here")                                  # saving while it cannot be read
    assert keystore.MARK in path.read_text(encoding="utf-8")


def test_a_copy_of_the_file_cannot_reach_the_real_keys(tmp_path, monkeypatch, credential_store):
    path = settings(tmp_path, monkeypatch, DATA)
    keystore.migrate(path)
    other = tmp_path / "copy.json"
    other.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    assert keystore.read_config(other)["gemini_api_key"] == ""
