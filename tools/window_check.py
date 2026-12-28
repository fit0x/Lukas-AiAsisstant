"""Open Lukas's window hidden, let it draw, and fail if it cannot. Used where there is no screen."""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv[:1])
from gui.window import MainWindow  # noqa: E402

window = MainWindow(str(Path(__file__).resolve().parent.parent / "app" / "face.png"))
window.show()
end = time.monotonic() + 5
while time.monotonic() < end:
    app.processEvents()
    time.sleep(0.02)
picture = window.grab().toImage()
colours = {picture.pixel(x, y) for x in range(0, picture.width(), 9) for y in range(0, picture.height(), 9)}
print(f"window drew {picture.width()}x{picture.height()} with {len(colours)} colours", flush=True)
os._exit(0 if len(colours) > 50 else 1)
