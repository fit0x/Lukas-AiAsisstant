"""Do added lines look like they hold a key? `secret_check.py` checks what is staged, `--history` every commit."""
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from core.logfile import _SECRETS  # noqa: E402

# the last pattern (anything after "password=") is for log lines: in source code it matches ordinary names
KEY_SHAPES = [pattern for pattern, _ in _SECRETS[:-1]]
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----\s*$")     # the header alone on its line, as in a key file
NEVER = re.compile(r"(^|/)(api_keys\.json|client_secret[^/]*\.json|long_term\.json|[^/]+\.pem|\.env)$")
IGNORED = ("tests/",)                                                   # made-up keys that test the filters


def found(diff: str) -> list[str]:
    bad, name = set(), ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name = line[6:]
            if NEVER.search(name):
                bad.add(name + " (this file must not be committed)")
        elif line.startswith("+") and not name.startswith(IGNORED):
            text = line[1:]
            shapes = [p for p in KEY_SHAPES if "PRIVATE KEY" not in p.pattern]
            if PRIVATE_KEY.search(text) or any(p.search(text) for p in shapes):
                bad.add(name)
    return sorted(bad)


def main() -> int:
    what = ["log", "-p", "--all", "--no-color"] if "--history" in sys.argv else ["diff", "--cached", "--no-color"]
    diff = subprocess.run(["git", *what], capture_output=True).stdout.decode("utf-8", "replace")
    bad = found(diff)
    for name in bad:
        print(f"possible key in: {name}")
    print("secret check: " + ("REFUSED" if bad else "nothing that looks like a key"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
