"""The PC's view of the phone: clicks and keys become the right requests. Run: python phone/tests/test_phone_view.py [picture.png]"""
import base64, os, sys, time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "app"))
from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from gui.phone_view import PhoneView

app = QApplication([])
phone = QImage(360, 800, QImage.Format.Format_RGB32)
phone.fill(QColor("#335577"))
data = QByteArray()
buf = QBuffer(data)
buf.open(QIODevice.OpenModeFlag.WriteOnly)
phone.save(buf, "JPG")
frame = base64.b64encode(bytes(data)).decode()


class Link:
    got = []

    def relayed(self):
        return False

    frames = 0

    def call(self, tool, args, timeout):
        if tool == "view_input":
            self.got.append(args)
            return True, "ok"
        Link.frames += 1
        return True, "" if Link.frames % 2 == 0 else frame          # "" = nothing moved: keep the picture


def wait(until):
    end = time.time() + 5
    while not until() and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    assert until(), Link.got


hud = QWidget()
hud.resize(900, 700)
hud.show()
view = PhoneView(hud, Link())
wait(lambda: not view._image.isNull() and Link.frames > 10)
assert not view._message, view._message
r = view.image_rect()
assert abs(r.width() / r.height() - 360 / 800) < 0.01 and view.rect().contains(r.toRect()), r
spot = lambda fx, fy: QPoint(round(r.x() + r.width() * fx), round(r.y() + r.height() * fy))
L, R, none = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier


def near(a, b):
    return abs(a - b) <= 30


Link.got.clear()
QTest.mouseClick(view, L, none, spot(0.25, 0.75))
wait(lambda: len(Link.got) == 1)
tap = Link.got[0]
assert tap["kind"] == "tap" and near(tap["x"], 2500) and near(tap["y"], 7500), tap
QTest.mouseClick(view, L, none, QPoint(3, 3))                      # outside the picture: nothing
QTest.mouseClick(view, R, none, spot(0.5, 0.5))                    # right click: back
wait(lambda: len(Link.got) == 2)
assert Link.got[1] == {"kind": "key", "key": "back"}, Link.got
QTest.mousePress(view, L, none, spot(0.5, 0.8))
QTest.mouseRelease(view, L, none, spot(0.5, 0.2))
wait(lambda: len(Link.got) == 3)
s = Link.got[2]
assert s["kind"] == "swipe" and near(s["y"], 8000) and near(s["y2"], 2000) and 100 <= s["ms"] <= 1500, s
p = QPointF(spot(0.5, 0.5))
QApplication.sendEvent(view, QWheelEvent(p, p, QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton, none,
                                         Qt.ScrollPhase.NoScrollPhase, False))
wait(lambda: len(Link.got) == 4)
assert Link.got[3]["kind"] == "swipe" and Link.got[3]["y"] > Link.got[3]["y2"], Link.got[3]   # wheel down = scroll down
Link.got.clear()
QTest.keyClicks(view, "hi there")
QTest.keyClick(view, Qt.Key.Key_Backspace)
QTest.keyClick(view, Qt.Key.Key_Return)
wait(lambda: Link.got and Link.got[-1].get("key") == "enter")
typed = "".join(i.get("text", "") for i in Link.got)
assert typed == "hi there" and Link.got[-2] == {"kind": "key", "key": "backspace"}, Link.got
hud.resize(700, 500)
app.processEvents()
assert view.size() == hud.size(), "does not follow the HUD"
if len(sys.argv) > 1:
    hud.resize(900, 700)
    app.processEvents()
    view.grab().save(sys.argv[1])
closed = []
view.closed.connect(lambda: closed.append(1))
view.close_view()
assert closed == [1]
print("PHONE VIEW TEST PASSED")
