"""A commit holding something shaped like a key is refused; ordinary code is not."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import secret_check  # noqa: E402


def added(name, *lines):
    return "\n".join([f"+++ b/{name}", *("+" + line for line in lines)])


def test_keys_and_private_files_are_refused_and_code_is_not():
    assert secret_check.found(added("app/x.py", "KEY = 'AIza" + "Q" * 35 + "'")) == ["app/x.py"]
    assert secret_check.found(added("notes.txt", "-----BEGIN RSA PRIVATE KEY-----")) == ["notes.txt"]
    assert secret_check.found(added("app/config/api_keys.json", "{}"))
    assert not secret_check.found(added("app/x.py", "password = settings.password_field",
                                        'if "-----BEGIN PRIVATE KEY-----" in text:'))
