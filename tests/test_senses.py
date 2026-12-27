import os, pathlib, sys, tempfile, time

os.environ.setdefault("LUKAS_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "app"))
import pytest
from core import chrome_data, lessons as L, watcher as W


def win(h, process, title, product="", minimized=False):
    return {"hwnd": h, "pid": h, "process": process, "title": title, "product": product, "minimized": minimized}


CHROME, GAME, SPOT = win(1, "chrome.exe", "Minecraft wiki - Google Chrome", "Google Chrome"), win(2, "javaw.exe", "Minecraft* 1.21.11", "OpenJDK"), win(3, "Spotify.exe", "Song", "Spotify")
ALL = [CHROME, GAME, SPOT]
game = lambda w: w is GAME


@pytest.mark.parametrize("said,recent,closes", [("the game", [CHROME, GAME], [2]), ("minecraft", [CHROME, GAME], [2]), ("close the game please", [], [2]), ("this", [GAME, CHROME], [2]), ("it", [SPOT], [3]),
                                                ("Google Chrome", [GAME], [1]), ("spotify", [], [3]), ("اللعبة", [CHROME], [2])])
def test_the_right_window_is_closed(said, recent, closes):
    picked, question = W.choose(said, ALL, recent, game)
    assert [w["hwnd"] for w in picked] == closes and not question


def test_it_asks_instead_of_guessing():
    assert W.choose("the game", [CHROME, SPOT], [CHROME], lambda w: False) == ([], "Which one is the game? Open now: Google Chrome, Spotify.")
    assert W.choose("this", ALL, [], game)[0] == [] and W.choose("this", ALL, [], game)[1]
    assert W.choose("photoshop", ALL, [CHROME], game) == ([], "")            # nothing by that name: never something else


@pytest.mark.parametrize("title,held", [("Qatar National Bank - Online Banking", True), ("Bitwarden vault", True), ("Sign in - Google Accounts", True), ("New Incognito Tab", True),
                                        ("YouTube", False), ("Minecraft 1.21", False), ("Signing bonus news", False), ("كلمة المرور", True)])
def test_private_pages_are_not_shown(monkeypatch, title, held):
    monkeypatch.setattr(W, "_password_focused", lambda: False)
    assert bool(W.Watcher().reason_to_hold({"title": title})) == held


def test_password_field_pauses(monkeypatch):
    monkeypatch.setattr(W, "_password_focused", lambda: True)
    assert W.Watcher().reason_to_hold({"title": "YouTube"})


def test_pictures_only_when_something_changed(monkeypatch):
    from PIL import Image
    w, colour = W.Watcher(), ["black"]
    monkeypatch.setattr(W.screenview, "capture", lambda: (Image.new("RGB", (1920, 1080), colour[0]), {}, 1.0))
    first = w.picture()
    assert first[:2] == b"\xff\xd8" and w.picture() is None
    colour[0] = "white"
    assert w.picture()


def test_learning(tmp_path):
    x = L.Lessons(tmp_path / "l.json")
    want = "play the music in spotify"
    bad = ("press_on_screen", {"what": "Play", "app": "Spotify"})
    assert "Do not repeat" in x.after(*bad, "Could not press: gone", want)
    assert x.after("press_keys", {"keys": "space", "app": "Spotify"}, "Pressed space. The screen changed.", want) == ""
    again = L.Lessons(tmp_path / "l.json")                                        # after a restart
    assert "press_keys(app=Spotify, keys=space)" in again.after(*bad, "Could not press: gone", "please play music on spotify")
    assert "press_keys" in again.for_prompt() and "music" in again.for_prompt()


def test_lessons_never_keep_typed_text(tmp_path):
    x = L.Lessons(tmp_path / "l.json")
    x.after("type_on_screen", {"field": "Message", "text": "SECRET"}, "Could not type: x", "write to Ann")
    x.after("browser_type", {"text": "SECRET", "number": 3}, "Typed.", "write to Ann")
    assert "SECRET" not in (tmp_path / "l.json").read_text("utf-8")


def test_waiting_for_the_user_is_not_a_failure(tmp_path):
    x = L.Lessons(tmp_path / "l.json")
    assert x.after("run_command", {}, "[CONFIRMATION_PENDING] ...", "a b c") == "" and x.after("computer_control", {"action": "close_app"}, "status=ask Which?", "a") == "" and not x.tried


def test_chrome_addresses_lose_private_parts():
    assert chrome_data.short("https://x.example/reset/page?token=SECRET#a") == "https://x.example/reset/page"


def test_chrome_history(monkeypatch, tmp_path):
    import json, sqlite3
    p = tmp_path / "Default"; p.mkdir()
    con = sqlite3.connect(p / "History"); now = int((time.time() + chrome_data.EPOCH) * 1e6)
    con.executescript("create table urls(id integer, url text, title text); create table visits(url integer, visit_time integer); create table downloads(target_path text, start_time integer, total_bytes integer, state integer)")
    con.executemany("insert into urls values(?,?,?)", [(1, "https://tea.example/a?k=1", "History of tea"), (2, "https://old.example/", "Old page")])
    con.executemany("insert into visits values(?,?)", [(1, now - 5_000_000), (1, now - 9_000_000), (2, now - 5 * 86400 * 1_000_000)]); con.commit(); con.close()
    (p / "Bookmarks").write_text(json.dumps({"roots": {"bar": {"name": "Bar", "children": [{"type": "url", "name": "Tea shop", "url": "https://shop.example/"}]}}}), "utf-8")
    monkeypatch.setattr(chrome_data, "ROOT", tmp_path)
    assert [(r["title"], r["visits"]) for r in chrome_data.history()] == [("History of tea", 2)]
    assert len(chrome_data.history(days=7)) == 2 and chrome_data.history("coffee") == [] and chrome_data.bookmarks("tea") == [("Bar", "Tea shop", "https://shop.example/")]


def test_talking_over_lukas():
    """A made-up voice through speakers, then a different one over it."""
    import numpy as np
    from core.barge import BargeIn
    R, B, rng = 16000, 1024, np.random.default_rng(3)

    def voice(f0, seconds, seed, low=0.0):
        t, r = np.arange(int(R * seconds)) / R, np.random.default_rng(seed)
        env = np.interp(t, np.arange(0, seconds + .12, .12), r.uniform(0, 1, int(seconds / .12) + 2)[:len(np.arange(0, seconds + .12, .12))] ** 2 * (1 - low) + low)
        return sum(np.sin(2 * np.pi * f0 * k * t) * r.uniform(.2, 1) / k for k in range(1, 28)) * env * .12
    mine, theirs = voice(110, 12, 1), voice(190, 1.5, 2, low=.5) * 1.6      # speech without long gaps

    def answer(b, start, user_at=None):
        mic = np.zeros(len(mine)); d = 3300; mic[d:] = mine[:-d] * .4
        if user_at: i = int(user_at * R); mic[i:i + len(theirs)] += theirs
        mic += rng.normal(0, .002, len(mic)); b.reset()
        for i in range(0, len(mine) - B, B):
            if i % 3200 < B: j = (i + 3199) // 3200 * 3200; b.playing((mine[j:j + 3200] * 32767).astype(np.int16), R, start + j / R)
            if b.hear((np.clip(mic[i:i + B], -1, 1) * 32767).astype(np.int16), now=start + (i + B) / R):
                return i / R
    b = BargeIn()
    assert answer(b, 1000) is None and answer(b, 1100) is None                     # never interrupts itself
    hit = answer(b, 1200, user_at=5)
    assert hit is not None and 5 <= hit < 6.6 and len(b.words()) > 5                # hears the other voice, and keeps its words
    before = b.margin; b.mistake()
    assert b.margin > before


def test_dead_microphone_is_noticed():
    import numpy as np
    from core import mic
    now = [0.0]; s = mic.Silence(lambda: now[0]); quiet, hiss = np.zeros((1024, 1), np.int16), np.full((1024, 1), 9, np.int16)
    s.note(quiet); now[0] = 3; assert not s.dead
    now[0] = 5; assert s.dead                                       # silent from the start
    s.note(hiss); now[0] = 20; s.note(quiet); assert not s.dead     # worked before: a quiet moment is fine
    now[0] = 40; assert s.dead


def test_a_working_microphone_is_chosen():
    from core import mic
    devices = [(1, "Microphone (Realtek(R) Audio)"), (2, "Headset (BTH-949)")]
    names = ["Headset (BTH-949)", "Microphone (Realtek(R) Audio)"]
    assert mic.find(lambda i: {1: 1, 2: 500}[i], names, devices) == (2, "Headset (BTH-949)")
    assert mic.find(lambda i: {1: 80, 2: 0}[i], names, devices)[0] == 1
    assert mic.find(lambda i: 0, names, devices) == (None, "")
    assert mic.find(lambda i: 0, names, devices[:1]) == (None, "new:Headset (BTH-949)")


@pytest.mark.parametrize("text,stock", [("I'm just a language model and can't help with that.", True), ("I\u2019m just a language model and can\u2019t help with that.", True),
    ("As a language model, I'm not able to assist you with that.", True), ("I'm a text-based AI, and that is outside of my capabilities", False), ("أنا مجرد نموذج لغوي ولا يمكنني المساعدة في ذلك.", True),
    ("I can't help with that link, but I can search for it.", False), ("Gemini is a large language model made by Google.", False), ("I'm Lukas. I can't close Lukas itself.", False)])
def test_stock_refusals(text, stock):
    from core.refusal import is_stock
    assert is_stock(text) == stock


def test_one_fresh_start_then_honesty():
    from core.refusal import Recovery
    now = [0]; x = Recovery(lambda: now[0])
    assert x.refused("a") == "retry" and x.take() == "a" and x.take() == ""
    now[0] = 10; assert x.refused("a") == "give up" and x.take() == ""
    assert x.refused("b") == "retry"
    now[0] = 500; assert x.refused("b") == "retry"


def test_pictures_pause_after_a_refusal():
    w = W.Watcher(); w.pause("a refusal", 60)
    assert w.reason_to_hold({"title": "YouTube"}) == "a refusal"
    w.pause("x", -1); assert w.paused() == ""


def test_microphone_report_is_measured():
    from core import mic
    r = mic.report(lambda i: {1: 1, 2: 900}[i], ["A", "B", "C"], [(1, "A"), (2, "B")])
    assert "A: DEAD" in r and "B: working" in r and "C: connected after" in r
