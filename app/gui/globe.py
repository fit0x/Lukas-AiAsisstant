"""gui/globe.py — planet mode: our own Earth, drawn straight onto the HUD.

No web page and no GPU. The sphere is ray-cast with numpy from satellite
pictures, then borders and names are drawn over it with QPainter, so only the
round planet appears and the HUD shows through around it.

Zoomed in past DETAIL_FROM the same round window fills with street-level map
pictures (gui/tiles.py), satellite or drawn map.

Data in assets/earth (all public domain):
    day.jpg, night.jpg         NASA Blue Marble and Black Marble
    cities / countries / borders .geojson     Natural Earth

`render_sphere` is plain numpy; `Globe` holds the camera and does the drawing.
"""
from __future__ import annotations

import json
import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
    QRadialGradient,
)

from gui import tiles as maps
from gui.style import px_font

DATA_DIR = Path(__file__).resolve().parent.parent / "assets" / "earth"

MIN_ZOOM, MAX_ZOOM = 1.0, 80000.0     # the closest shows about 150 m across
DETAIL_FROM = 10.0                    # from here on, street-level pictures
EARTH_M = 6378137.0                   # radius, metres
TILE_M = 156543.03392                 # metres per pixel of a level-0 tile at the equator
HOME = (22.0, 45.0)          # where the globe faces when first opened (lat, lon)


def vec(lat, lon):
    """Unit vectors for latitude/longitude in degrees (scalars or arrays)."""
    la, lo = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


def basis(lat0: float, lon0: float):
    """(forward, right, up) of a camera looking down at lat0/lon0."""
    la, lo = math.radians(lat0), math.radians(lon0)
    f = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
    r = np.array([-math.sin(lo), math.cos(lo), 0.0])
    u = np.array([-math.sin(la) * math.cos(lo), -math.sin(la) * math.sin(lo), math.cos(la)])
    return f, r, u


def sun_vector(now: datetime | None = None):
    """Where the sun is overhead right now, so day and night fall correctly."""
    now = now or datetime.now(timezone.utc)
    day = now.timetuple().tm_yday
    decl = -23.44 * math.cos(2 * math.pi * (day + 10) / 365.0)
    hours = now.hour + now.minute / 60.0
    return vec(decl, -15.0 * (hours - 12.0))


class EarthData:
    """The pictures and map data, loaded once on a background thread."""

    _shared = None

    def __init__(self):
        self.ready = False
        self.error = ""
        self.day: list = []          # [(pixels, width, height)], largest first
        self.night: list = []
        self.borders = None          # (points Nx3, line id per point)
        self.countries: list = []    # (name, rank)
        self.country_vec = None
        self.cities: list = []       # (name, rank, population, capital)
        self.city_vec = None
        threading.Thread(target=self._load, daemon=True, name="earth-data").start()

    @classmethod
    def shared(cls) -> "EarthData":
        if cls._shared is None:
            cls._shared = cls()
        return cls._shared

    @staticmethod
    def _pyramid(path: Path, size, levels: int):
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None          # these are our own, very large, files
        im = Image.open(path)
        im.draft("RGB", size)                  # decode the JPEG small: fast, less memory
        im = im.convert("RGB")
        if im.width > size[0]:
            im = im.resize(size, Image.BILINEAR)
        out = []
        for i in range(levels):
            a = np.asarray(im)
            packed = a[..., 0].astype(np.uint32) << 16
            packed |= a[..., 1].astype(np.uint32) << 8
            packed |= a[..., 2]
            out.append((packed.ravel(), im.width, im.height))
            del a
            if i < levels - 1:
                im = im.reduce(2)
        return out

    def _load(self):
        try:
            self.day = self._pyramid(DATA_DIR / "day.jpg", (10800, 5400), 4)
            self.night = self._pyramid(DATA_DIR / "night.jpg", (5400, 2700), 3)
            self._load_vectors()
            self.ready = True
        except Exception as e:
            self.error = str(e)
            print(f"[Planet] could not load the Earth data: {e}")

    def _load_vectors(self):
        def features(name):
            with open(DATA_DIR / name, encoding="utf-8") as f:
                return json.load(f)["features"]

        pts, ids, line = [], [], 0
        for ft in features("borders.geojson"):
            g = ft["geometry"]
            parts = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
            for part in parts:
                a = np.asarray(part, dtype=np.float64)
                pts.append(vec(a[:, 1], a[:, 0]))
                ids.append(np.full(len(a), line))
                line += 1
        self.borders = (np.concatenate(pts), np.concatenate(ids))

        rows = []
        for ft in features("countries.geojson"):
            p = ft["properties"]
            rows.append((int(p.get("LABELRANK", 6)), p.get("NAME", ""), p["LABEL_Y"], p["LABEL_X"]))
        rows.sort()
        self.countries = [(n, r) for r, n, _, _ in rows]
        self.country_vec = vec(np.array([r[2] for r in rows]), np.array([r[3] for r in rows]))

        rows = []
        for ft in features("cities.geojson"):
            p = ft["properties"]
            lon, lat = ft["geometry"]["coordinates"][:2]
            rows.append((int(p.get("scalerank", 10)), -int(p.get("pop_max") or 0),
                         p.get("name") or "", int(p.get("adm0cap") or 0), lat, lon))
        rows.sort(key=lambda r: (r[0] - r[3], r[1]))
        self.cities = [(r[2], r[0], -r[1], r[3]) for r in rows]
        self.city_vec = vec(np.array([r[4] for r in rows]), np.array([r[5] for r in rows]))


def _sample(level, lat, lon, smooth: bool):
    """RGB (float32 arrays) of one picture level at lat/lon degrees."""
    pix, w, h = level
    u = (lon + 180.0) * (w / 360.0)
    v = (90.0 - lat) * (h / 180.0)
    if not smooth:
        c = pix[np.clip(v.astype(np.int32), 0, h - 1) * w + (u.astype(np.int32) % w)]
        return [((c >> s) & 255).astype(np.float32) for s in (16, 8, 0)]
    u -= 0.5
    v -= 0.5
    u0 = np.floor(u)
    v0 = np.floor(v)
    fu, fv = u - u0, v - v0
    x0 = u0.astype(np.int32) % w
    x1 = (x0 + 1) % w
    y0 = np.clip(v0.astype(np.int32), 0, h - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    taps = ((pix[y0 * w + x0], (1 - fu) * (1 - fv)), (pix[y0 * w + x1], fu * (1 - fv)),
            (pix[y1 * w + x0], (1 - fu) * fv), (pix[y1 * w + x1], fu * fv))
    out = []
    for s in (16, 8, 0):
        acc = 0
        for c, wt in taps:
            acc = acc + ((c >> s) & 255).astype(np.float32) * wt
        out.append(acc)
    return out


def _level_for(levels, need_px_per_deg: float):
    """The smallest picture that still has enough pixels for this view."""
    for level in reversed(levels):
        if level[1] / 360.0 >= need_px_per_deg:
            return level
    return levels[0]


_geo_cache: dict = {}
_geo_lock = threading.Lock()


def _geometry(D: int, lat0: float, zoom: float):
    """Everything about the view that does not change while the Earth only
    turns east-west: which pixels are on the planet and what each one sees."""
    key = (D, round(lat0, 3), round(zoom, 3))
    with _geo_lock:
        g = _geo_cache.get(key)
    if g is not None:
        return g
    half = D / 2.0
    axis = (np.arange(D, dtype=np.float32) + 0.5 - half) / half
    X, Y = np.meshgrid(axis, -axis)
    r2 = X * X + Y * Y
    idx = np.flatnonzero(r2 <= 1.0)
    X, Y, r2 = X.ravel()[idx], Y.ravel()[idx], r2.ravel()[idx]
    edge = np.clip((1.0 - np.sqrt(r2)) * half, 0.0, 1.0)     # one soft pixel at the rim
    sx, sy = X / np.float32(zoom), Y / np.float32(zoom)
    sz = np.sqrt(np.clip(1.0 - sx * sx - sy * sy, 0.0, 1.0))
    c, s = np.float32(math.cos(math.radians(lat0))), np.float32(math.sin(math.radians(lat0)))
    px = sz * c - sy * s          # world position, with longitude 0 in front
    py = sx
    pz = sy * c + sz * s
    lat = np.degrees(np.arcsin(np.clip(pz, -1.0, 1.0)))
    dlon = np.degrees(np.arctan2(py, px))
    rim = np.sqrt(np.clip(1.0 - r2, 0.0, 1.0))               # 1 centre, 0 at the edge
    g = (idx, px, py, pz, lat, dlon, rim, edge)
    with _geo_lock:
        if len(_geo_cache) >= 3:
            _geo_cache.pop(next(iter(_geo_cache)))
        _geo_cache[key] = g
    return g


def render_sphere(data: EarthData, D: int, lat0: float, lon0: float, zoom: float,
                  sun, smooth: bool) -> np.ndarray:
    """A D x D premultiplied ARGB picture of the planet seen from lat0/lon0."""
    idx, px, py, pz, lat, dlon, rim, edge = _geometry(D, lat0, zoom)
    lon = dlon + np.float32(lon0)
    need = (D / 2.0) * zoom * math.pi / 180.0
    day = _sample(_level_for(data.day, need), lat, lon, smooth)
    night = _sample(_level_for(data.night, need), lat, lon, smooth)

    lo = math.radians(lon0)           # turn the sun the other way instead of the Earth
    sx = np.float32(sun[0] * math.cos(lo) + sun[1] * math.sin(lo))
    sy = np.float32(-sun[0] * math.sin(lo) + sun[1] * math.cos(lo))
    d = px * sx + py * sy + pz * np.float32(sun[2])
    k = np.clip(d * 3.0 + 0.55, 0.0, 1.0)          # 1 day, 0 night
    # Zoomed in, the point is to see the place, so the night side is lifted.
    lift = min(1.0, max(0.0, (zoom - 1.3) / 2.5)) * 0.85
    light = k + (1.0 - k) * np.float32(lift)
    lum = 0.14 + light * (0.80 + 0.18 * np.clip(d, 0.0, 1.0))
    city = (1.0 - k) * np.float32(1.5)
    haze = (1.0 - rim) ** 3 * np.float32(0.85)
    glow = 0.25 + 0.75 * light

    out = []
    for ch, sky, tint in ((0, 90.0, 0.95), (1, 160.0, 1.0), (2, 255.0, 1.12)):
        lights = np.clip(night[ch] - (8.0, 10.0, 24.0)[ch], 0.0, 255.0)   # lights, not moonlit land
        col = day[ch] * lum * np.float32(tint) + lights * city
        col = col * (1.0 - haze) + np.float32(sky) * haze * glow
        out.append((np.clip(col, 0.0, 255.0) * edge).astype(np.uint32))

    img = np.zeros(D * D, dtype=np.uint32)
    img[idx] = ((edge * 255).astype(np.uint32) << 24) | (out[0] << 16) | (out[1] << 8) | out[2]
    return img.reshape(D, D)


def _polyline(xy: np.ndarray) -> QPolygonF:
    """A QPolygonF filled straight from an (n, 2) array."""
    n = len(xy)
    poly = QPolygonF()
    poly.fill(QPointF(), n)
    ptr = poly.data()
    ptr.setsize(16 * n)
    np.frombuffer(ptr, dtype=np.float64)[:] = xy.ravel()
    return poly


class Globe:
    """The camera over the planet: flying, dragging, zooming and painting."""

    def __init__(self):
        self.data = EarthData.shared()
        self.lat, self.lon = HOME
        self.zoom = 1.0
        self.marker = None             # (lat, lon, name) of the last place flown to
        self.dragging = False
        self.dirty = True
        self._flight = None
        self._drag_last = None
        self._moved = 0.0
        self._pix = None
        self._key = None
        self._sharp = None             # (view, picture) finished by the worker
        self._working = False
        self._disc = (0.0, 0.0, 1.0)   # centre and radius as last painted
        self._dpr = 1.0
        self.style = "satellite"       # or "map": what the close-up shows
        self._switch: dict = {}        # style -> where its button was painted
        self._tiles = None

    # ── camera ──────────────────────────────────────────────────────────────
    def fly_to(self, lat: float, lon: float, zoom: float, name: str = "") -> None:
        lat = max(-89.0, min(89.0, float(lat)))
        lon = (float(lon) + 180.0) % 360.0 - 180.0
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, float(zoom)))
        a, b = vec(self.lat, self.lon), vec(lat, lon)
        angle = math.acos(max(-1.0, min(1.0, float(a @ b))))
        # pull back far enough to have both places in view, then dive
        half = (math.log(self.zoom) + math.log(zoom)) / 2
        dip = max(0.0, half - math.log(max(1.0, 1.0 / angle))) if angle > 1e-6 else 0.0
        self._flight = (time.time(), 1.4 + angle * 0.45 + dip * 0.12, a, b, angle, self.zoom, zoom, dip, lat, lon)
        if zoom >= DETAIL_FROM:                 # fetch where we are going while we travel
            self._want(lat, lon, zoom)
        self.marker = (lat, lon, name) if name else None

    def zoom_by(self, factor: float) -> None:
        self._flight = None
        self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, self.zoom * factor))
        self._moved = time.time()
        self.dirty = True

    def set_style(self, style: str) -> None:
        if style in maps.STYLES and style != self.style:
            self.style = style
            self.dirty = True

    def zoom_at(self, factor: float, x: float, y: float) -> None:
        """Zoom keeping the place under the pointer where it is (close up only)."""
        cx, cy, R = self._disc
        if self.zoom * factor < DETAIL_FROM or math.hypot(x - cx, y - cy) > R:
            return self.zoom_by(factor)

        def offset():
            per_px = math.degrees(1.0 / (R * self.zoom))
            return (y - cy) * per_px, (x - cx) * per_px / max(0.1, math.cos(math.radians(self.lat)))

        down, right = offset()
        lat, lon = self.lat - down, self.lon + right
        self.zoom_by(factor)
        down, right = offset()
        self.lat = max(-85.0, min(85.0, lat + down))
        self.lon = (lon - right + 180.0) % 360.0 - 180.0

    def contains(self, x: float, y: float) -> bool:
        cx, cy, R = self._disc
        return math.hypot(x - cx, y - cy) <= R

    def press(self, x: float, y: float) -> None:
        for style, box in self._switch.items():
            if box.contains(x, y):
                return self.set_style(style)
        self._flight = None
        self.marker = None
        self.dragging = True
        self._drag_last = (x, y)

    def drag(self, x: float, y: float) -> None:
        if not self.dragging:
            return
        lx, ly = self._drag_last
        self._drag_last = (x, y)
        per_px = math.degrees(1.0 / (self._disc[2] * self.zoom))
        self.lon = (self.lon - (x - lx) * per_px / max(0.1, math.cos(math.radians(self.lat)))
                    + 180.0) % 360.0 - 180.0
        self.lat = max(-85.0, min(85.0, self.lat + (y - ly) * per_px))
        self._moved = time.time()
        self.dirty = True

    def release(self) -> None:
        self.dragging = False
        self._moved = time.time()

    def step(self, dt: float) -> bool:
        """Advance the animation; True when the picture needs repainting."""
        now = time.time()
        if self._flight is not None:
            t0, dur, a, b, angle, z0, z1, dip, lat, lon = self._flight
            x = min(1.0, (now - t0) / dur)
            s = x * x * (3 - 2 * x)
            if x >= 1.0:
                self.lat, self.lon, self.zoom = lat, lon, z1
                self._flight = None
            else:
                if angle > 1e-7:
                    m = min(1.0, max(0.0, (x - 0.15) / 0.7))        # travel while pulled back
                    m = m * m * (3 - 2 * m)
                    v = (math.sin((1 - m) * angle) * a + math.sin(m * angle) * b) / math.sin(angle)
                    self.lat = math.degrees(math.asin(max(-1.0, min(1.0, float(v[2])))))
                    self.lon = math.degrees(math.atan2(float(v[1]), float(v[0])))
                logz = math.log(z0) + (math.log(z1) - math.log(z0)) * s - math.sin(math.pi * s) * dip
                self.zoom = max(MIN_ZOOM, math.exp(logz))
            self._moved = now
            self.dirty = True
        if self.dirty:
            return True
        # one last, sharper render once things have stopped moving
        return self._key is not None and not self._key[-1] and now - self._moved > 0.25

    # ── drawing ─────────────────────────────────────────────────────────────
    def paint(self, p: QPainter, cx: float, cy: float, R: float, dpr: float) -> None:
        self._disc = (cx, cy, R)
        pad = R * 0.14
        side = 2 * (R + pad)
        if not self.data.ready:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(6, 24, 48))
            p.drawEllipse(QPointF(cx, cy), R, R)
            p.setPen(QColor(150, 200, 255))
            p.setFont(px_font(13, spacing=3))
            p.drawText(QRectF(cx - R, cy - 12, 2 * R, 24), Qt.AlignmentFlag.AlignCenter,
                       "GLOBE DATA MISSING" if self.data.error else "LOADING EARTH…")
            return

        self._dpr = dpr
        now = time.time()
        moving = self.dragging or self._flight is not None or now - self._moved <= 0.25
        view = (round(self.lat, 7), round(self.lon, 7), round(self.zoom, 4), round(R), dpr,
                int(now // 60))
        if self.zoom >= DETAIL_FROM:
            return self._paint_close(p, cx, cy, R, pad, side, dpr, view, moving)
        self._switch = {}
        full = min(960, int(2 * R * dpr))
        done = self._sharp
        sharp = not moving and done is not None and done[0] == view
        key = view + (sharp,)
        if key != self._key:
            if sharp:
                buf = done[1]
            else:
                buf = render_sphere(self.data, min(full, 440), self.lat, self.lon, self.zoom,
                                    sun_vector(), False)
            D = buf.shape[0]
            pm = QPixmap(int(side * dpr), int(side * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            q = QPainter(pm)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            c = QPointF(R + pad, R + pad)
            self._paint_air(q, c, R, pad)
            img = QImage(buf.data, D, D, 4 * D, QImage.Format.Format_ARGB32_Premultiplied)
            q.drawImage(QRectF(c.x() - R, c.y() - R, 2 * R, 2 * R), img)
            self._paint_map(q, c.x(), c.y(), R)
            q.end()
            self._pix, self._key = pm, key
            self.dirty = False
        if not moving and not sharp and not self._working:
            self._sharpen(view, full, self.lat, self.lon, self.zoom)
        p.drawPixmap(QPointF(cx - R - pad, cy - R - pad), self._pix)

    # ── close up: street-level pictures ─────────────────────────────────────
    def _layout(self, lat: float, lon: float, zoom: float):
        """(level, screen px per tile px, world x, world y, tiles across) for a view."""
        R, dpr = self._disc[2], self._dpr
        per_px = TILE_M * math.cos(math.radians(lat))       # metres per level-0 pixel here
        z = max(2, min(maps.MAX_LEVEL, round(math.log2(per_px * R * zoom * dpr / EARTH_M))))
        k = R * zoom / EARTH_M * per_px / 2 ** z
        world = 256.0 * 2 ** z
        wx = (lon + 180.0) / 360.0 * world
        wy = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * world
        return z, k, wx, wy, 2 ** z

    def _visible(self, z, k, wx, wy, n):
        """Tiles that reach into the round window, nearest the middle first."""
        reach = self._disc[2] / k
        out = []
        for ty in range(max(0, int((wy - reach) // 256)), min(n - 1, int((wy + reach) // 256)) + 1):
            for tx in range(int((wx - reach) // 256), int((wx + reach) // 256) + 1):
                dx = max(tx * 256 - wx, 0, wx - (tx + 1) * 256)
                dy = max(ty * 256 - wy, 0, wy - (ty + 1) * 256)
                if math.hypot(dx, dy) <= reach:
                    out.append((math.hypot((tx + .5) * 256 - wx, (ty + .5) * 256 - wy), tx, ty))
        return [(tx, ty) for _, tx, ty in sorted(out)]

    def _want(self, lat: float, lon: float, zoom: float) -> None:
        if self._disc[2] <= 1.0:
            return
        if self._tiles is None:
            self._tiles = maps.shared()
        z, k, wx, wy, n = self._layout(lat, lon, zoom)
        self._tiles.want([(s, z, tx % n, ty) for tx, ty in self._visible(z, k, wx, wy, n)
                          for s in maps.STYLES[self.style]])

    def _draw_tile(self, q: QPainter, source: str, z: int, tx: int, ty: int, box: QRectF) -> bool:
        """The tile, or a blurrier stretch of a wider one while it is on its way."""
        for up in range(0, 7):
            if z - up < 0:
                break
            image = self._tiles.get((source, z - up, tx >> up, ty >> up))
            if image is not None:
                size = 256.0 / (1 << up)
                q.drawImage(box, image, QRectF((tx % (1 << up)) * size, (ty % (1 << up)) * size, size, size))
                return True
        return False

    def _paint_close(self, p: QPainter, cx: float, cy: float, R: float, pad: float, side: float,
                     dpr: float, view, moving: bool) -> None:
        if self._tiles is None:
            self._tiles = maps.shared()
        if self._flight is None:
            self._want(self.lat, self.lon, self.zoom)
        key = view + (self.style, self._tiles.version, moving)
        if key != self._key:
            z, k, wx, wy, n = self._layout(self.lat, self.lon, self.zoom)
            spots = self._visible(z, k, wx, wy, n)
            base = maps.STYLES[self.style][0]
            missing = any(self._tiles.get((base, z, tx % n, ty)) is None for tx, ty in spots)
            pm = QPixmap(int(side * dpr), int(side * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            q = QPainter(pm)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            c = QPointF(R + pad, R + pad)
            self._paint_air(q, c, R, pad)
            lens = QPainterPath()
            lens.addEllipse(c, R, R)
            q.save()
            q.setClipPath(lens)
            q.fillPath(lens, QColor(8, 22, 38))
            if missing and self.zoom < 400:             # the planet itself until the pictures land
                buf = render_sphere(self.data, 440, self.lat, self.lon, self.zoom, sun_vector(), False)
                q.drawImage(QRectF(c.x() - R, c.y() - R, 2 * R, 2 * R),
                            QImage(buf.data, 440, 440, 4 * 440, QImage.Format.Format_ARGB32_Premultiplied))
            snap = lambda v: round(v * dpr) / dpr           # shared edges, so no seams
            for source in maps.STYLES[self.style]:
                for tx, ty in spots:
                    left = c.x() + (tx * 256 - wx) * k
                    top = c.y() + (ty * 256 - wy) * k
                    box = QRectF(QPointF(snap(left), snap(top)), QPointF(snap(left + 256 * k), snap(top + 256 * k)))
                    self._draw_tile(q, source, z, tx % n, ty, box)
            edge = QRadialGradient(c, R)
            edge.setColorAt(0.86, QColor(60, 140, 255, 0))
            edge.setColorAt(1.0, QColor(60, 140, 255, 110))
            q.fillPath(lens, QBrush(edge))
            q.restore()
            q.setPen(QPen(QColor(90, 175, 255, 200), 1.5))
            q.setBrush(Qt.BrushStyle.NoBrush)
            q.drawEllipse(c, R, R)
            self._paint_marker(q, c, wx, wy, k, z, R)
            q.end()
            self._pix, self._key = pm, key
            self.dirty = False
        p.drawPixmap(QPointF(cx - R - pad, cy - R - pad), self._pix)
        self._paint_switch(p, cx, cy, R)

    def _paint_marker(self, q: QPainter, c: QPointF, wx: float, wy: float, k: float, z: int, R: float) -> None:
        if not self.marker:
            return
        lat, lon, name = self.marker
        world = 256.0 * 2 ** z
        x = c.x() + ((lon + 180.0) / 360.0 * world - wx) * k
        y = c.y() + ((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * world - wy) * k
        if math.hypot(x - c.x(), y - c.y()) > R * 0.95:
            return
        q.setPen(QPen(QColor(0, 8, 20), 4))
        q.setBrush(Qt.BrushStyle.NoBrush)
        q.drawEllipse(QPointF(x, y), 10, 10)
        q.setPen(QPen(QColor(0, 230, 255), 2))
        q.drawEllipse(QPointF(x, y), 10, 10)
        q.setBrush(QColor(0, 230, 255))
        q.drawEllipse(QPointF(x, y), 3, 3)
        if name:
            q.setFont(px_font(14))
            path = QPainterPath()
            path.addText(x - q.fontMetrics().horizontalAdvance(name.upper()) / 2, y - 18, q.font(), name.upper())
            q.setPen(QPen(QColor(0, 8, 20, 220), 3.5))
            q.setBrush(Qt.BrushStyle.NoBrush)
            q.drawPath(path)
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(120, 240, 255))
            q.drawPath(path)

    def _paint_switch(self, p: QPainter, cx: float, cy: float, R: float) -> None:
        """SATELLITE / MAP buttons, how wide the view is, and whose pictures these are."""
        p.save()
        p.setFont(px_font(11, spacing=1))
        width, top = 92.0, cy + R - 46
        self._switch = {"satellite": QRectF(cx - width - 2, top, width, 22), "map": QRectF(cx + 2, top, width, 22)}
        for style, box in self._switch.items():
            on = style == self.style
            p.setPen(QPen(QColor(90, 175, 255), 1))
            p.setBrush(QColor(0, 150, 220, 235) if on else QColor(3, 14, 28, 220))
            p.drawRoundedRect(box, 11, 11)
            p.setPen(QColor(255, 255, 255) if on else QColor(160, 205, 255))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, style.upper())
        across = 2 * EARTH_M / self.zoom
        text = f"{across / 1000:,.0f} km across" if across >= 3000 else f"{across:,.0f} m across"
        if self._tiles is not None and self._tiles.failing:
            text = "NO INTERNET — map pictures cannot load"
        p.setFont(px_font(10))
        for line, y in ((text, top - 18), (maps.CREDIT[self.style], cy + R - 20)):
            w = p.fontMetrics().horizontalAdvance(line) + 14
            back = QRectF(cx - w / 2, y, w, 15)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(2, 10, 20, 190))
            p.drawRoundedRect(back, 7, 7)
            p.setPen(QColor(215, 232, 255))
            p.drawText(back, Qt.AlignmentFlag.AlignCenter, line)
        p.restore()

    def _sharpen(self, view, D: int, lat: float, lon: float, zoom: float) -> None:
        """Render the full-quality picture off the window's thread, so a still
        globe gets crisp without the HUD ever stopping."""
        self._working = True

        def work():
            try:
                self._sharp = (view, render_sphere(self.data, D, lat, lon, zoom,
                                                   sun_vector(), True))
            except Exception as e:
                print(f"[Planet] render failed: {e}")
            finally:
                self._working = False

        threading.Thread(target=work, daemon=True, name="earth-render").start()

    @staticmethod
    def _paint_air(p: QPainter, c: QPointF, R: float, pad: float) -> None:
        """The thin blue glow of the atmosphere around the planet."""
        out = R + pad
        g = QRadialGradient(c, out)
        g.setColorAt(0.0, QColor(80, 160, 255, 0))
        g.setColorAt((R - 2) / out, QColor(90, 175, 255, 190))
        g.setColorAt((R + pad * 0.35) / out, QColor(50, 130, 255, 60))
        g.setColorAt(1.0, QColor(30, 100, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(c, out, out)

    def _project(self, pts: np.ndarray, cx: float, cy: float, R: float, limit: float = 1.0):
        """Screen x, y and visibility for world points."""
        f, r, u = basis(self.lat, self.lon)
        x = (pts @ r) * self.zoom
        y = (pts @ u) * self.zoom
        seen = (pts @ f > 0.05) & (x * x + y * y <= limit * limit)
        return cx + x * R, cy - y * R, seen

    def _paint_map(self, p: QPainter, cx: float, cy: float, R: float) -> None:
        pts, ids = self.data.borders
        x, y, seen = self._project(pts, cx, cy, R, 0.995)
        ok = seen[:-1] & seen[1:] & (ids[:-1] == ids[1:])
        edges = np.flatnonzero(np.diff(np.concatenate(([False], ok, [False])).astype(np.int8)))
        xy = np.column_stack((x, y))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 236, 190, 120 if self.zoom > 1.5 else 75),
                      1.0 if self.zoom > 3 else 0.7))
        for a, b in zip(edges[::2], edges[1::2]):
            p.drawPolyline(_polyline(xy[a:b + 1]))

        taken: list = []

        def label(text, px, py, size, colour, centred):
            p.setFont(px_font(size))
            fm = p.fontMetrics()
            w, h = fm.horizontalAdvance(text), fm.height()
            left = px - w / 2 if centred else px + 6
            box = QRectF(left - 2, py - h / 2, w + 4, h)
            if any(box.intersects(o) for o in taken):
                return False
            if math.hypot(box.center().x() - cx, box.center().y() - cy) + w / 2 > R * 0.99:
                return False
            taken.append(box)
            path = QPainterPath()
            path.addText(left, py + fm.ascent() / 2 - 1, p.font(), text)
            p.setPen(QPen(QColor(0, 8, 20, 190), 2.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(colour)
            p.drawPath(path)
            return True

        marked = self.marker[2].upper() if self.marker else None
        if self.marker:
            mx, my, mseen = self._project(vec(*self.marker[:2])[None, :], cx, cy, R, 0.97)
            if mseen[0]:
                p.setPen(QPen(QColor(0, 230, 255), 1.6))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(mx[0], my[0]), 9, 9)
                p.setBrush(QColor(0, 230, 255))
                p.drawEllipse(QPointF(mx[0], my[0]), 2.5, 2.5)
                label(self.marker[2].upper(), mx[0], my[0] - 20, 15, QColor(120, 240, 255), True)

        step = math.log2(self.zoom)
        x, y, seen = self._project(self.data.country_vec, cx, cy, R, 0.9)
        rank_max = 2 + step * 1.6
        count = 0
        for i in np.flatnonzero(seen):
            name, rank = self.data.countries[i]
            if rank > rank_max or count >= 30 or name.upper() == marked:
                continue
            count += label(name.upper(), x[i], y[i], 11, QColor(235, 244, 255, 215), True)

        x, y, seen = self._project(self.data.city_vec, cx, cy, R, 0.93)
        rank_max = step * 2.3
        count = 0
        for i in np.flatnonzero(seen):
            name, rank, _pop, capital = self.data.cities[i]
            if rank - capital > rank_max:
                continue
            if label(name, x[i], y[i], 10, QColor(255, 214, 120), False):
                p.setBrush(QColor(255, 214, 120))
                p.setPen(QPen(QColor(0, 8, 20), 1))
                p.drawEllipse(QPointF(x[i], y[i]), 2.6, 2.6)
                count += 1
                if count >= 55:
                    break
