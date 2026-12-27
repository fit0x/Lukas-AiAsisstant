"""The log rotates while running and never holds a key."""
from core import logfile


def test_keys_are_blanked_and_ordinary_lines_are_not(tmp_path):
    log = logfile.RotatingLog(tmp_path / "x.log")
    secrets = ["AIza" + "B" * 35, "sk_" + "a1" * 20, "123456789:" + "A" * 35, "ghp_" + "z" * 36]
    log.write("calling https://host/x?key=abcdef1234567890&v=1 with " + " and ".join(secrets) + "\n")
    log.write('headers {"xi-api-key": "abcdefabcdef1234"} Authorization: Bearer ya29.abcdefgh12345\n')
    ordinary = "[LUKAS] open_app (45 ms) -> token count 12, password field skipped, key pressed: enter\n"
    log.write(ordinary)
    text = (tmp_path / "x.log").read_text(encoding="utf-8")
    for s in secrets + ["abcdef1234567890", "abcdefabcdef1234", "ya29.abcdefgh12345"]:
        assert s not in text, s
    assert "?key=[hidden]&v=1" in text and ordinary in text


def test_it_rotates_and_keeps_only_a_few(tmp_path):
    log = logfile.RotatingLog(tmp_path / "x.log", max_bytes=200, keep=2)
    for i in range(60):
        log.write(f"line {i:03d} " + "." * 20 + "\n")
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["x.1.log", "x.2.log", "x.log"]
    assert all(p.stat().st_size <= 260 for p in tmp_path.iterdir())
    assert "line 059" in "".join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())
