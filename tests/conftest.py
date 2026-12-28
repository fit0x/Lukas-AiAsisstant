"""No test may touch the real credential store: they get one in memory."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from core import keystore  # noqa: E402


class MemoryStore:
    def __init__(self):
        self.entries = {}

    def get_password(self, service, account):
        return self.entries.get((service, account))

    def set_password(self, service, account, value):
        self.entries[(service, account)] = value

    def delete_password(self, service, account):
        self.entries.pop((service, account), None)


if sys.platform != "win32":             # Windows locks the secrets file to the account; elsewhere a throwaway key
    from cryptography.fernet import Fernet
    os.environ.setdefault("LUKAS_SECRET_KEY", Fernet.generate_key().decode())


@pytest.fixture(autouse=True)
def credential_store(monkeypatch):
    store = MemoryStore()
    monkeypatch.setattr(keystore, "_backend", store)
    monkeypatch.setattr(keystore, "_cache", {})
    return store
