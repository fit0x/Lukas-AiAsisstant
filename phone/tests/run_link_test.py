"""The Java phone code against app/core/phone_link.py on this PC. Run: python phone/tests/run_link_test.py"""
import base64, os, subprocess, sys, tempfile, threading, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "app"))
from core import phone_link, screen_share

SIZE = 60_000 if len(sys.argv) > 1 else 300_000          # keep the public relay load small
asked_screen = []
screen_share.grab = lambda width, quality: asked_screen.append((width, quality)) or os.urandom(SIZE)  # never the real screen

tools = Path(os.environ.get("LUKAS_ANDROID_TOOLS", Path.home() / "lukas-android-tools"))
jdk = next((tools / "jdk").glob("*")) / "bin"
out = Path(tempfile.mkdtemp())
src = ROOT / "phone" / "src" / "app" / "lukas" / "phone"
subprocess.run([jdk / "javac.exe", "-encoding", "utf-8", "-d", out, src / "Json.java", src / "PcLink.java", src / "Mqtt.java",
                ROOT / "phone" / "tests" / "LinkTest.java"], check=True)

PORT = 18766
# run_link_test.py [relay host]: without one, the direct route is tested
RELAY = sys.argv[1] if len(sys.argv) > 1 else ""
log = []
asked = []
link = phone_link.PhoneLink(hello=lambda: {"assistant": "Lukas", "gemini_key": "test-key"},
                            ask_pc=lambda text, confirm: asked.append(text) or "it is noon",
                            log=log.append, state=out / "state.json", port=PORT,
                            relays=phone_link.RELAYS if RELAY else ())
assert link.start()
if RELAY:
    time.sleep(4)                                   # let the PC subscribe on the relay
    print("route: relay", RELAY)
else:
    print("route: direct")
code = link.open_pairing()


def phone(with_code):
    return subprocess.Popen([jdk / "java.exe", "-Dfile.encoding=UTF-8", "-cp", out, "LinkTest", str(PORT), with_code,
                             *([RELAY] if RELAY else [])],
                            stdout=subprocess.PIPE, text=True, encoding="utf-8")


# the app file is served while pairing is open
apk = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/lukas.apk", timeout=10).read()
assert apk == phone_link.APK.read_bytes(), "download differs"
print("download ok,", len(apk), "bytes")

# a wrong code gets nothing
wrong = phone("AAAA-AAAA-AAAA").communicate(timeout=30)[0]
assert "welcome" not in wrong and link.channel is None, wrong
print("wrong code refused")

p = phone(code)
for _ in range(200):
    if asked and link.channel:
        break
    time.sleep(0.1)
time.sleep(0.5)
print("PC -> phone:", link.call("phone_status", {"x": 1}, 10))
assert link.approve_on_phone("yes please") is True and link.approve_on_phone("no thanks") is False
print("confirm/cancel ok")
for _ in range(3):
    ok, frame = link.call("view_frame", {"size": SIZE}, 20)
    assert ok and len(base64.b64decode(frame)) == SIZE, (ok, frame[:100])
print("phone screen ->", SIZE, "bytes x3 ok")
ok, why = link.call("view_input", {"kind": "tap"}, 10)
assert not ok and why == "Stopped on the phone.", (ok, why)
print("phone refusal reaches the PC ok")
for _ in range(100):
    if asked_screen:
        break
    time.sleep(0.1)
time.sleep(1.5)
link.call("phone_ring", {}, 10)
said = p.communicate(timeout=30)[0]
print("\n".join(l for l in said.splitlines() if not l.startswith("phone ran")))
assert "welcome assistant=Lukas key=test-key" in said and "pc answered: it is noon" in said
assert asked == ["what time is it — مرحبا"], asked
assert f"pc screen bytes: {SIZE}" in said and asked_screen == [(640, 40)], (said[-300:], asked_screen)
print("pc screen -> phone ok")
# pairing window closed once a phone joined
try:
    urllib.request.urlopen(f"http://127.0.0.1:{PORT}/lukas.apk", timeout=10)
    raise SystemExit("download still open")
except urllib.error.HTTPError as e:
    assert e.code == 404
link.stop()
print("LINK TEST PASSED")
