"""gui/stage.py — what Lukas shows inside his own window: web, photos, PDFs, text, folders.

One surface that takes the place of the core while something is open and gives
it back when closed. Video and sound use the player the window already has.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QIcon, QImageReader, QKeySequence, QPainter, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPlainTextEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from gui.style import hud_font, mono_font
from gui.theme import C
from core import local_only

ROOT = Path(__file__).resolve().parent.parent.parent
PHOTOS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico", ".svg"}
MEDIA = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".m4v", ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}
TEXTS = {".txt", ".md", ".py", ".js", ".ts", ".json", ".log", ".csv", ".ini", ".cfg", ".toml", ".yaml", ".yml", ".xml",
         ".html", ".css", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".php", ".sh", ".bat", ".ps1", ".sql", ".docx"}
SEARCH = "https://www.google.com/search?q="


def web_address(target: str) -> str:
    """An address for what was asked: the URL itself, or a search for the words."""
    t = target.strip()
    if re.match(r"^https?://", t, re.I):
        return t
    if " " not in t and re.match(r"^[\w-]+(\.[\w-]+)+(:\d+)?(/.*)?$", t):
        return "https://" + t
    return SEARCH + urllib.parse.quote_plus(t)


class _Photo(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene_.addItem(self.item)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.fitted = True

    def show_file(self, path: str) -> bool:
        reader = QImageReader(path)
        reader.setAutoTransform(True)                       # phone photos stored sideways
        image = reader.read()
        if image.isNull():
            return False
        self.item.setPixmap(QPixmap.fromImage(image))
        self.scene_.setSceneRect(self.item.boundingRect())
        self.fit()
        return True

    def fit(self):
        self.resetTransform()
        r = self.item.boundingRect()
        if not r.isEmpty():
            if r.width() > self.viewport().width() or r.height() > self.viewport().height():
                self.fitInView(r, Qt.AspectRatioMode.KeepAspectRatio)
            self.centerOn(self.item)
        self.fitted = True

    def wheelEvent(self, e):
        factor = 1.2 ** (e.angleDelta().y() / 120.0)
        if 0.02 < self.transform().m11() * factor < 40:
            self.scale(factor, factor)
            self.fitted = False

    def mouseDoubleClickEvent(self, e):
        self.fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fitted:
            self.fit()


class Stage(QWidget):
    closed = pyqtSignal()
    play = pyqtSignal(str, str)                 # video or sound for the window's player: path, title
    ask_download = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kind = ""
        self.path = ""
        self._web = None
        self._pdf = None
        self.setStyleSheet(
            f"QWidget {{ background: {C.BG}; color: {C.TEXT}; }}"
            f"QPushButton {{ color: {C.PRI}; background: {C.PANEL}; border: 1px solid {C.BORDER}; border-radius: 6px; padding: 4px 10px; }}"
            f"QPushButton:hover {{ border-color: {C.PRI}; }}"
            f"QLineEdit {{ background: {C.PANEL}; border: 1px solid {C.BORDER_B}; border-radius: 6px; padding: 4px 8px; }}"
            f"QPlainTextEdit, QListWidget {{ background: {C.PANEL}; border: none; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 8)
        outer.setSpacing(6)
        bar = QHBoxLayout()
        self.back_b = self._button("◀", lambda: self.browse("back"))
        self.forward_b = self._button("▶", lambda: self.browse("forward"))
        self.reload_b = self._button("⟳", lambda: self.browse("reload"))
        self.address = QLineEdit()
        self.address.setPlaceholderText("Address or search")
        self.address.returnPressed.connect(lambda: self.open_url(self.address.text()))
        self.title = QLabel()
        self.title.setFont(hud_font(9))
        self.prev_b = self._button("‹ Previous", lambda: self.step(-1))
        self.next_b = self._button("Next ›", lambda: self.step(1))
        for w in (self.back_b, self.forward_b, self.reload_b):
            bar.addWidget(w)
        bar.addWidget(self.address, stretch=3)
        bar.addWidget(self.title, stretch=2)
        for w in (self.prev_b, self.next_b, self._button("✕ Close", self.close_stage)):
            bar.addWidget(w)
        outer.addLayout(bar)
        self.pages = QStackedWidget()
        self.photo = _Photo()
        self.photo.setStyleSheet("border: none;")
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(mono_font(10))
        self.folder = QListWidget()
        self.folder.setIconSize(QSize(72, 72))
        self.folder.itemActivated.connect(lambda item: self.open_path(item.data(Qt.ItemDataRole.UserRole)))
        for page in (self.photo, self.text, self.folder):
            self.pages.addWidget(page)
        outer.addWidget(self.pages, stretch=1)
        for key, step in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, 1)):
            sc = QShortcut(QKeySequence(key), self.photo)
            sc.setContext(Qt.ShortcutContext.WidgetShortcut)
            sc.activated.connect(lambda s=step: self.step(s))

    def _button(self, label, action):
        b = QPushButton(label)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda _=False: action())
        return b

    def _show(self, kind: str, page: QWidget, title: str) -> None:
        self.kind = kind
        self.pages.setCurrentWidget(page)
        for w in (self.back_b, self.forward_b, self.reload_b, self.address):
            w.setVisible(kind == "web")
        for w in (self.prev_b, self.next_b):
            w.setVisible(kind == "photo")
        self.title.setText(title[:90])
        page.setFocus()

    # ── opening ─────────────────────────────────────────────────────────────
    def open_path(self, path: str) -> str:
        """Show a file or folder. Returns what was shown, or raises ValueError with why not."""
        p = Path(path)
        if p.is_dir():
            return self._open_folder(p)
        if not p.is_file():
            raise ValueError("there is no such file")
        ext = p.suffix.lower()
        if ext in PHOTOS:
            if not self.photo.show_file(str(p)):
                raise ValueError("that picture could not be read")
            self.path = str(p)
            self._show("photo", self.photo, p.name)
            return f"picture {p.name}"
        if ext in MEDIA:
            self.play.emit(str(p), p.name)
            return f"playing {p.name}"
        if ext == ".pdf":
            return self._open_pdf(p)
        if ext in TEXTS:
            if ext == ".docx":
                import docx
                content = "\n".join(q.text for q in docx.Document(str(p)).paragraphs)
            else:
                content = p.read_bytes()[:2_000_000].decode("utf-8", "replace")
            self.text.setPlainText(content)
            self.path = str(p)
            self._show("text", self.text, p.name)
            return f"text of {p.name}"
        raise ValueError(f"Lukas cannot show {ext or 'that kind of'} files; ask to open it with its own program")

    def _open_folder(self, p: Path) -> str:
        self.folder.clear()
        entries = sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))[:600]
        if p.parent != p:
            up = QListWidgetItem("⬑  ..")
            up.setData(Qt.ItemDataRole.UserRole, str(p.parent))
            self.folder.addItem(up)
        thumbs = 0
        for e in entries:
            item = QListWidgetItem(("📁  " if e.is_dir() else "     ") + e.name)
            item.setData(Qt.ItemDataRole.UserRole, str(e))
            if e.suffix.lower() in PHOTOS and thumbs < 120:
                reader = QImageReader(str(e))
                reader.setAutoTransform(True)
                size = reader.size()
                if size.isValid():
                    reader.setScaledSize(size.scaled(72, 72, Qt.AspectRatioMode.KeepAspectRatio))
                    image = reader.read()
                    if not image.isNull():
                        item.setIcon(QIcon(QPixmap.fromImage(image)))
                        thumbs += 1
            self.folder.addItem(item)
        self.path = str(p)
        self._show("folder", self.folder, str(p))
        return f"folder {p.name} with {len(entries)} items"

    def _open_pdf(self, p: Path) -> str:
        from PyQt6.QtPdf import QPdfDocument
        from PyQt6.QtPdfWidgets import QPdfView
        if self._pdf is None:
            self._pdf = QPdfView(self)
            self._doc = QPdfDocument(self)
            self._pdf.setDocument(self._doc)
            self._pdf.setPageMode(QPdfView.PageMode.MultiPage)
            self._pdf.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self.pages.addWidget(self._pdf)
        self._doc.close()
        if self._doc.load(str(p)) != QPdfDocument.Error.None_:
            raise ValueError("that PDF could not be read (it may need a password)")
        self.path = str(p)
        self._show("pdf", self._pdf, f"{p.name} · {self._doc.pageCount()} pages")
        return f"PDF {p.name}"

    def step(self, by: int) -> None:
        """The picture before or after this one in its folder."""
        if self.kind != "photo":
            return
        here = Path(self.path)
        pictures = sorted((f for f in here.parent.iterdir() if f.suffix.lower() in PHOTOS), key=lambda f: f.name.lower())
        if pictures:
            at = pictures.index(here) if here in pictures else 0
            nxt = pictures[(at + by) % len(pictures)]
            if self.photo.show_file(str(nxt)):
                self.path = str(nxt)
                self.title.setText(nxt.name)

    # ── the browser ─────────────────────────────────────────────────────────
    def web(self):
        if self._web is None:
            from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
            from PyQt6.QtWebEngineWidgets import QWebEngineView

            profile = self._profile = QWebEngineProfile("lukas", self)      # sign-ins are kept here
            profile.setPersistentStoragePath(str(ROOT / "data" / "web"))
            profile.setCachePath(str(ROOT / "data" / "web" / "cache"))
            profile.downloadRequested.connect(self.ask_download.emit)

            from PyQt6.QtWebEngineCore import QWebEngineUrlRequestInterceptor

            class Gate(QWebEngineUrlRequestInterceptor):     # Chromium has its own network stack
                def interceptRequest(self, info):
                    url = info.requestUrl()
                    if (local_only.is_on() and url.scheme() in ("http", "https", "ws", "wss", "ftp")
                            and not local_only.is_loopback(url.host())):
                        info.block(True)

            self._gate = Gate(self)
            profile.setUrlRequestInterceptor(self._gate)

            class Page(QWebEnginePage):
                def createWindow(self, _kind):      # "open in a new tab" stays in this one
                    return self

            view = self._web = QWebEngineView()
            view.setPage(Page(profile, view))           # permissions (camera, location) are never granted by default
            view.urlChanged.connect(lambda u: self.address.setText(u.toString()))
            view.titleChanged.connect(lambda t: self.title.setText(t[:90]) if self.kind == "web" else None)
            self.pages.addWidget(view)
        return self._web

    def open_url(self, target: str) -> str:
        url = web_address(target)
        view = self.web()
        view.load(QUrl(url))
        self.address.setText(url)
        self._show("web", view, "")
        return url

    def browse(self, what: str) -> None:
        if self._web is not None and self.kind == "web":
            getattr(self._web, what)()

    def script(self, js: str, done) -> None:
        """Run JavaScript in the page; done() gets the result."""
        self._web.page().runJavaScript(js, done)

    def close_stage(self) -> None:
        if self._web is not None and self.kind == "web":
            self._web.load(QUrl("about:blank"))            # stops any sound from the page
        self.photo.item.setPixmap(QPixmap())
        self.text.clear()
        self.folder.clear()
        self.kind = ""
        self.closed.emit()


# ── what the voice does in the page ─────────────────────────────────────────
READ_JS = "JSON.stringify({title: document.title, url: location.href, text: (document.body ? document.body.innerText : '').slice(0, 6000)})"

FIND_JS = """(() => { const want = %s.toLowerCase();
  const all = [...document.querySelectorAll('a,button,[role=button],[role=link],[role=tab],[role=menuitem],input[type=submit],input[type=button],summary,label')];
  const name = e => (e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').trim().replace(/\\s+/g, ' ');
  const seen = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const hits = all.filter(e => seen(e) && name(e).toLowerCase().includes(want));
  hits.sort((a, b) => name(a).length - name(b).length);
  document.querySelectorAll('[data-lukas]').forEach(e => e.removeAttribute('data-lukas'));
  if (!hits.length) return '';
  hits[0].setAttribute('data-lukas', '1');
  return name(hits[0]).slice(0, 200) || %s; })()"""

CLICK_JS = "(() => { const e = document.querySelector('[data-lukas]'); if (!e) return false; e.scrollIntoView({block: 'center'}); e.click(); return true; })()"

TYPE_JS = """(() => { const text = %s, enter = %s;
  const ok = e => e && (e.tagName === 'TEXTAREA' || e.isContentEditable || (e.tagName === 'INPUT' && !['button','submit','checkbox','radio','file','hidden'].includes(e.type)));
  const seen = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
  let e = ok(document.activeElement) ? document.activeElement
    : [...document.querySelectorAll('input[type=search],input[name=q],input[name=search_query],input[type=text],input:not([type]),textarea')].find(seen);
  if (!e) return 'nobox';
  if (e.type === 'password' || /cc-|card|cvc|password/i.test((e.autocomplete || '') + ' ' + (e.name || ''))) return 'secret';
  e.focus();
  if (e.isContentEditable) { document.execCommand('selectAll', false, null); document.execCommand('insertText', false, text); }
  else { const set = Object.getOwnPropertyDescriptor(e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, 'value').set;
         set.call(e, text); e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); }
  const search = /search|^q$|query|find|بحث/i.test([e.type, e.name, e.placeholder, e.getAttribute('aria-label'), e.id].join(' '));
  if (enter && search) { if (e.form) e.form.requestSubmit(); else e.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true})); return 'sent'; }
  return enter ? 'confirm' : 'typed'; })()"""

ENTER_JS = """(() => { const e = document.activeElement; if (!e) return false;
  if (e.form) e.form.requestSubmit(); else e.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true})); return true; })()"""


def js_string(value: str) -> str:
    return json.dumps(str(value))
