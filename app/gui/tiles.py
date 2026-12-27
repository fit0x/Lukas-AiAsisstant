"""gui/tiles.py — the street-level map pictures planet mode zooms into.

Fetched from the internet a square at a time, only for what is on screen, and
kept on disk so a place seen before costs no data.

    satellite   Esri World Imagery, with Esri's road and place-name overlays
    map         OpenStreetMap's drawn map (its usage policy: say who is asking,
                keep what was fetched, no more than two downloads at once)
"""
from __future__ import annotations

import threading
import time
import urllib.request
from collections import OrderedDict
from pathlib import Path

from PyQt6.QtGui import QImage

_ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"
SOURCES = {
    "sat":   _ESRI.format("World_Imagery"),
    "roads": _ESRI.format("Reference/World_Transportation"),
    "names": _ESRI.format("Reference/World_Boundaries_and_Places"),
    "osm":   "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
}
STYLES = {"satellite": ("sat", "roads", "names"), "map": ("osm",)}
CREDIT = {"satellite": "Imagery and roads © Esri, Maxar, Earthstar Geographics", "map": "© OpenStreetMap contributors"}
MAX_LEVEL = 19
CACHE = Path(__file__).resolve().parent.parent.parent / "data" / "map_cache"
AGENT = "LukasAssistant/1.0 (personal desktop map)"
KEEP_IN_MEMORY = 500
KEEP_ON_DISK = 400 * 1024 * 1024
FRESH_FOR = 30 * 86400


class Tiles:
    def __init__(self, folder: Path = CACHE, workers: int = 6):
        self.folder = folder
        self.version = 0                    # goes up whenever a picture arrives
        self.failing = False                # nothing could be fetched just now
        self._memory: OrderedDict = OrderedDict()
        self._wanted: list = []
        self._busy: set = set()
        self._failed: dict = {}
        self._cv = threading.Condition()
        self._osm = threading.Semaphore(2)
        for i in range(workers):
            threading.Thread(target=self._work, daemon=True, name=f"map-{i}").start()
        threading.Thread(target=self._prune, daemon=True, name="map-prune").start()

    def get(self, key):
        """The picture for (source, z, x, y) if it is already here."""
        with self._cv:
            image = self._memory.get(key)
            if image is not None:
                self._memory.move_to_end(key)
            return image

    def want(self, keys: list) -> None:
        """What is needed on screen now, most important first. Replaces the last list,
        so places already scrolled past are not downloaded."""
        with self._cv:
            self._wanted = [k for k in keys if k not in self._memory]
            self._cv.notify_all()

    def _next(self):
        now = time.time()
        for key in self._wanted:
            if key not in self._busy and key not in self._memory and now - self._failed.get(key, 0) > 15:
                return key
        return None

    def _work(self) -> None:
        while True:
            with self._cv:
                key = self._next()
                if key is None:
                    self._cv.wait(2.0)
                    continue
                self._busy.add(key)
            image = None
            try:
                image = self._load(key)
            except Exception as e:
                if not self.failing:
                    print(f"[Planet] map picture not fetched: {type(e).__name__}: {e}")
            with self._cv:
                self._busy.discard(key)
                if image is None:
                    self._failed[key] = time.time()
                    self.failing = True
                else:
                    self.failing = False
                    self._memory[key] = image
                    while len(self._memory) > KEEP_IN_MEMORY:
                        self._memory.popitem(last=False)
                self.version += 1

    def _load(self, key):
        source, z, x, y = key
        path = self.folder / source / str(z) / f"{x}_{y}"
        data = b""
        try:
            if time.time() - path.stat().st_mtime < FRESH_FOR:
                data = path.read_bytes()
        except OSError:
            pass
        if not data:
            data = self._download(source, z, x, y)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            except OSError:
                pass
        image = QImage.fromData(data)
        if image.isNull():
            path.unlink(missing_ok=True)
            return None
        return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)

    def _download(self, source, z, x, y) -> bytes:
        url = SOURCES[source].format(z=z, x=x, y=y)
        request = urllib.request.Request(url, headers={"User-Agent": AGENT})
        if source == "osm":
            with self._osm, urllib.request.urlopen(request, timeout=12) as r:
                return r.read()
        with urllib.request.urlopen(request, timeout=12) as r:
            return r.read()

    def _prune(self) -> None:
        """Keep the folder from growing for ever: oldest pictures go first."""
        try:
            files = [(p.stat().st_mtime, p.stat().st_size, p) for p in self.folder.rglob("*") if p.is_file()]
            total = sum(size for _, size, _ in files)
            for _, size, path in sorted(files, key=lambda f: f[0]):
                if total <= KEEP_ON_DISK:
                    break
                path.unlink(missing_ok=True)
                total -= size
        except OSError:
            pass


_shared: Tiles | None = None


def shared() -> Tiles:
    global _shared
    if _shared is None:
        _shared = Tiles()
    return _shared
