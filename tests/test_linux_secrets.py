"""Away from Windows the secrets file's key lives in the desktop's credential store."""
import keyring
import pytest

from lukas import store


def test_the_key_is_made_once_and_never_while_reading(monkeypatch, credential_store):
    monkeypatch.setattr(store.sys, "platform", "linux")
    monkeypatch.delenv("LUKAS_SECRET_KEY", raising=False)
    monkeypatch.setattr(keyring, "get_password", credential_store.get_password)
    monkeypatch.setattr(keyring, "set_password", credential_store.set_password)
    with pytest.raises(RuntimeError, match="missing"):
        store._crypt(b"x", False)
    assert not credential_store.entries
    locked = store._crypt(b"token", True)
    assert b"token" not in locked and store._crypt(locked, False) == b"token" and len(credential_store.entries) == 1
