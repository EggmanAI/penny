# penny_paper.py - reading along in a PDF that is open in any program (Chrome, Edge, Acrobat...).
#
# Windows reads the words in the window, on this PC. If the PDF file itself is found too, its pages are laid over what
# is seen, so every word has its exact place, the other pages are known as well, and marks stay on the words when
# the page is scrolled or zoomed. The file is only ever read, never changed.
import ctypes
import difflib
import json
import os
import re
import threading
import time
from ctypes import wintypes
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Signal

user32, dwmapi = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("dwmapi")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsIconic.argtypes = user32.IsWindowVisible.argtypes = [wintypes.HWND]
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

BROWSERS = re.compile(r"\s+[-–—]\s+(?:Google Chrome|(?:Personal|Work|Profile \d+)\s*[-–—]\s*Microsoft.?\s*Edge|Microsoft.?\s*Edge|"
                      r"Mozilla Firefox|Brave|Opera|Adobe Acrobat.*|SumatraPDF|Foxit.*)$", re.I)
VIEWERS = re.compile(r"Acrobat|SumatraPDF|Foxit", re.I)
PLACES = ("Downloads", "Documents", "Desktop", "OneDrive/Documents", "OneDrive/Desktop", "OneDrive/Dokumente")
CHROME = {"Chrome_WidgetWin_1": 135}  # tabs, address and the bar of the viewer: never a page under there
PDFIUM = threading.RLock()  # the PDF library may only be used by one thread at a time, whatever the file
SETTLE_S = 0.16  # still this long: look again properly


def plain(word):
    return re.sub(r"[^0-9a-z]+", "", word.lower())


def tokens(text):
    return [t for t in (plain(w) for w in re.split(r"\s+|(?<=\w)[-/](?=\w)", text)) if t]


class Word:
    """A word and its place on the screen. `at` is (page, number on that page) when the file is known."""

    __slots__ = ("text", "key", "x", "y", "w", "h", "at")

    def __init__(self, text, x, y, w, h, at=None):
        self.text, self.key, self.x, self.y, self.w, self.h, self.at = text, plain(text), x, y, w, h, at


# --------------------------------------------------------------- the file
class Document:
    """The PDF on disk: what is on every page and where."""

    def __init__(self, path):
        import pypdfium2

        self.path, self.name = Path(path), Path(path).stem
        with PDFIUM:
            self.pdf = pypdfium2.PdfDocument(str(path))
            self.count = len(self.pdf)
        self.pages, self.sizes = {}, {}

    def words(self, n):
        """[(text, x, y, w, h)] in points, from the top left corner of the page."""
        with PDFIUM:
            if n not in self.pages:
                page = self.pdf[n]
                high, text = page.get_height(), page.get_textpage()
                out, letters, box = [], "", None
                for i in range(min(text.count_chars(), 30000)):
                    c = text.get_text_range(i, 1)
                    if not c or c.isspace() or c in "￾\x02":
                        if letters:
                            out.append((letters, box[0], high - box[3], box[2] - box[0], box[3] - box[1]))
                        letters, box = "", None
                        continue
                    left, bottom, right, top = text.get_charbox(i, loose=True)
                    if box and (abs(bottom - box[1]) > (top - bottom) * 0.8 or left < box[0] - 1):  # a new line without a space
                        out.append((letters, box[0], high - box[3], box[2] - box[0], box[3] - box[1]))
                        letters, box = "", None
                    letters += c
                    box = [left, bottom, right, top] if box is None else [
                        min(box[0], left), min(box[1], bottom), max(box[2], right), max(box[3], top)]
                if letters:
                    out.append((letters, box[0], high - box[3], box[2] - box[0], box[3] - box[1]))
                self.pages[n] = out
            return self.pages[n]

    def size(self, n):
        if n not in self.sizes:
            with PDFIUM:
                self.sizes[n] = self.pdf[n].get_size()
        return self.sizes[n]

    def wide(self, n):
        return self.size(n)[0]

    def high(self, n):
        return self.size(n)[1]

    def lines(self, n):
        """Which line each word of a page is on."""
        out, at, y = [], 0, None
        for _, _, top, _, high in self.words(n):
            at += y is not None and abs(top - y) > high * 0.6
            out.append(at)
            y = top
        return out

    def text(self, n):
        out, y = [], None
        for word, _, top, _, high in self.words(n):
            if y is not None:
                out.append("\n" if abs(top - y) > high * 0.6 else " ")
            out.append(word)
            y = top
        return "".join(out)

    def whole(self, most=40000):
        parts, size = [], 0
        for n in range(self.count):
            part = f"--- page {n + 1} ---\n{self.text(n)}"
            if size + len(part) > most:
                parts.append(f"(pages {n + 1} to {self.count} do not fit here)")
                break
            parts.append(part)
            size += len(part)
        return "\n".join(parts)

    def outline(self, most=1100):
        """The first words of every page."""
        each = max(24, min(70, most // max(1, self.count) - 6))
        return "; ".join(f"p{n + 1}: {' '.join(self.text(n).split())[:each]}" for n in range(min(self.count, 60)))[:most + 200]

    def where(self, phrase):
        """(page, first word, last word) of these words, or None."""
        best = None
        for n in range(self.count):
            found = find([w[0] for w in self.words(n)], phrase, self.lines(n))
            if found and (best is None or found[2] > best[0]):
                best = found[2], n, found[0], found[1]
        return best[1:] if best else None


def find(words, phrase, line=None):
    """(first, last, how sure) where these words stand in the text. The same spelling, stars and dots included, comes first,
    then a place where they stand alone on their line, like a term in a list. `line`: the line each word is on."""
    want, exact = tokens(phrase), phrase.split()
    if not want:
        return None
    for i in range(len(words) - len(exact) + 1):
        if not exact[0][:1].isalnum() and words[i:i + len(exact)] == exact:
            return i, i + len(exact) - 1, 1.02
    keys = [(i, k) for i, w in enumerate(words) if (k := plain(w))]
    flat = [k for _, k in keys]
    n, first = len(want), None
    for i in range(len(flat) - n + 1):
        if flat[i:i + n] == want:
            a, b = keys[i][0], keys[i + n - 1][0]
            alone = line and line[a] == line[b] and not any(  # but for its number or star
                re.search(r"[^\W\d_]{2}", words[k]) for k in range(max(0, a - 14), min(len(words), b + 15)) if line[k] == line[a] and not a <= k <= b)
            if alone or not line:
                return a, b, 1.01 if alone else 1.0
            first = first or (a, b, 1.0)
    if first:
        return first
    best = (0.0, 0, 0)
    target = " ".join(want)
    matcher = difflib.SequenceMatcher(autojunk=False)
    matcher.set_seq2(target)
    for size in {n, n + 1, max(1, n - 1)}:
        for i in range(len(flat) - size + 1):
            if n > 2 and not set(flat[i:i + size]) & set(want):
                continue
            matcher.set_seq1(" ".join(flat[i:i + size]))
            if matcher.real_quick_ratio() > best[0] and matcher.quick_ratio() > best[0] and (r := matcher.ratio()) > best[0]:
                best = r, i, i + size - 1
    return (keys[best[1]][0], keys[best[2]][0], best[0]) if best[0] >= (0.78 if n > 1 else 0.84) else None


class Library:
    """Finds the file behind a window title."""

    def __init__(self):
        self.files, self.listed, self.titles, self.open = [], 0.0, {}, {}

    @staticmethod
    def opened_lately(seen):
        """From Windows' own list. On a thread of its own: it needs another kind of COM than the text recognition."""
        folder = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Recent"
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            shell = win32com.client.Dispatch("WScript.Shell")
            for link in sorted(folder.glob("*.pdf.lnk"), key=lambda f: -f.stat().st_mtime)[:40]:
                target = Path(shell.CreateShortcut(str(link)).TargetPath)
                if target.suffix.lower() == ".pdf" and target.is_file():
                    seen[target] = link.stat().st_mtime
        except Exception:  # there are still the usual folders
            pass

    def recent(self):
        if time.monotonic() - self.listed < 20 and self.files:
            return self.files
        seen = {}
        helper = threading.Thread(target=self.opened_lately, args=(seen,), daemon=True)
        helper.start()
        helper.join(3)
        seen = dict(seen)
        for place in PLACES:
            root = Path.home() / place
            for pattern in ("*.pdf", "*/*.pdf", "*/*/*.pdf"):
                try:
                    for n, file in enumerate(root.glob(pattern)):
                        if n > 600:
                            break
                        seen.setdefault(file, file.stat().st_mtime)
                except OSError:
                    pass
        # A copy she saved herself is a picture of the pages: the one with the text is meant.
        self.files = sorted((f for f in seen if not re.search(r" with notes \d{4}-\d\d-\d\d", f.name)), key=lambda f: -seen[f])
        self.listed = time.monotonic()
        return self.files

    def title_of(self, file):
        if file not in self.titles:
            try:
                import pypdfium2

                with PDFIUM:
                    pdf = pypdfium2.PdfDocument(str(file))
                    self.titles[file] = plain(pdf.get_metadata_dict().get("Title") or "")
                    pdf.close()
            except Exception:
                self.titles[file] = ""
        return self.titles[file]

    def find(self, title):
        name = plain(re.sub(r"\.pdf\b.*$", "", BROWSERS.sub("", title).strip(), flags=re.I))
        if len(name) < 3:
            return None
        files = self.recent()
        hit = next((f for f in files if plain(f.stem) == name), None)
        hit = hit or next((f for f in files[:80] if self.title_of(f) == name), None)
        hit = hit or (next((f for f in files if len(name) > 11 and (plain(f.stem).startswith(name) or name.startswith(plain(f.stem)) and len(f.stem) > 11)), None))
        if hit is None:
            return None
        return self.document(hit)

    def like(self, said):
        """The PDF somebody means by a few words of its name, or None."""
        want = {w for w in tokens(re.sub(r"\b(?:my|the|a|an|this|that|pdf|file|document|worksheet|copy|of|on|in|to|for)\b", " ", said, flags=re.I)) if len(w) > 1 or w.isdigit()}
        if not want:
            return None
        files = self.recent()[:400]
        scores = [(sum(w in have or any(len(w) > 4 and (h.startswith(w[:5])) for h in have) for w in want) / len(want), -i)
                  for i, f in enumerate(files) for have in [set(tokens(re.sub(r"[_\-.]+", " ", f.stem)))]]
        best = max(scores, default=(0, 0))
        return self.document(files[-best[1]]) if best[0] >= 0.6 else None

    def document(self, file):
        if file not in self.open:
            try:
                self.open = {**dict(list(self.open.items())[-2:]), file: Document(file)}
            except Exception as exc:
                print(f"paper: {type(exc).__name__}: {exc}")
                return None
        return self.open[file]


# ----------------------------------------------------------- what is seen
class Eyes:
    """Windows' own text recognition, and pictures of a window without Penny's drawings."""

    def __init__(self):
        import mss
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine

        self.engine = OcrEngine.try_create_from_user_profile_languages() or OcrEngine.try_create_from_language(Language("en-US"))
        if self.engine is None:
            raise RuntimeError("Windows has no text recognition installed")
        self.camera = mss.mss()

    def grab(self, box):
        x, y, w, h = box
        shot = self.camera.grab({"left": int(x), "top": int(y), "width": int(w), "height": int(h)})
        return np.frombuffer(shot.bgra, np.uint8).reshape(shot.height, shot.width, 4)

    def read(self, picture, x0=0, y0=0):
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        high, wide = picture.shape[:2]
        writer = DataWriter()
        opaque = picture.copy()
        opaque[..., 3] = 255
        writer.write_bytes(opaque.tobytes())
        bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, wide, high)
        out = []
        for line in self.engine.recognize_async(bitmap).get().lines:
            for word in line.words:
                r = word.bounding_rect
                out.append(Word(word.text, x0 + r.x, y0 + r.y, r.width, r.height))
        return out


def lay_over(page, seen, rough=6.0):
    """How a page lies on the screen: (scale, x, y), or None when it is not there."""
    mine, theirs = {}, {}
    for i, (text, *_rest) in enumerate(page):
        mine.setdefault(plain(text), []).append(i)
    for w in seen:
        theirs.setdefault(w.key, []).append(w)
    pairs = [(page[a[0]], theirs[k][0]) for k, a in mine.items() if len(k) > 2 and len(a) == 1 and len(theirs.get(k, ())) == 1]
    if len(pairs) < 5:
        return None
    p = np.array([[a[1], a[2] + a[4] / 2] for a, _ in pairs])
    q = np.array([[b.x, b.y + b.h / 2] for _, b in pairs])
    dice, best = np.random.default_rng(3), None
    for _ in range(90):  # a few wrong pairs must not spoil it
        i, j = dice.choice(len(pairs), 2, replace=False)
        far = np.hypot(*(p[i] - p[j]))
        if far < 60:
            continue
        s = np.hypot(*(q[i] - q[j])) / far
        if not 0.3 < s < 8:
            continue
        o = q[i] - p[i] * s
        good = np.hypot(*(p * s + o - q).T) < rough
        if best is None or good.sum() > best.sum():
            best = good
    if best is None or best.sum() < 5 or best.sum() < 0.35 * len(pairs):
        return None
    a, b = p[best], q[best]
    ca, cb = a.mean(0), b.mean(0)
    s = float(((a - ca) * (b - cb)).sum() / ((a - ca) ** 2).sum())
    return s, float(cb[0] - s * ca[0]), float(cb[1] - s * ca[1]), int(best.sum())


class View:
    """What is in the window in front, as far as it can be read."""

    def __init__(self, window, title, box, words, document=None, places=None):
        self.window, self.title, self.box, self.words = window, title, box, words
        self.document, self.places = document, places or {}  # page -> (scale, x, y)
        self.when = time.monotonic()

    def page(self):
        """The page that takes most of the window."""
        count = {}
        for w in self.words:
            if w.at:
                count[w.at[0]] = count.get(w.at[0], 0) + 1
        return max(count, key=count.get) if count else None

    def locate(self, phrase):
        """The words themselves, in reading order, or []."""
        found = find([w.text for w in self.words], phrase)
        return self.words[found[0]:found[1] + 1] if found else []

    def stretch(self, page, first, last):
        """These words of a page, if they can be seen now."""
        return [w for w in self.words if w.at and w.at[0] == page and first <= w.at[1] <= last]


def rows(words):
    """Boxes around words, one for each line: [x, y, w, h]."""
    out = []
    for w in words:
        if out and abs((w.y + w.h / 2) - (out[-1][1] + out[-1][3] / 2)) < max(w.h, out[-1][3]) * 0.6 and w.x >= out[-1][0]:
            x, y, r, b = out[-1][0], min(out[-1][1], w.y), max(out[-1][0] + out[-1][2], w.x + w.w), max(out[-1][1] + out[-1][3], w.y + w.h)
            out[-1] = [x, y, r - x, b - y]
        else:
            out.append([w.x, w.y, w.w, w.h])
    return out


def front_window():
    """(handle, title, class, box) of the window in front, unless it is one of ours or the desktop."""
    window, pid = user32.GetForegroundWindow(), wintypes.DWORD()
    if not window or user32.IsIconic(window):
        return None
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    title, name, rect = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(128), wintypes.RECT()
    user32.GetWindowTextW(window, title, 512)
    user32.GetClassNameW(window, name, 128)
    if pid.value == os.getpid() or name.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return None
    if dwmapi.DwmGetWindowAttribute(window, 9, ctypes.byref(rect), ctypes.sizeof(rect)):
        return None
    box = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
    return (window, title.value, name.value, box) if box[2] > 200 and box[3] > 200 else None


def wheel(view, turns):
    """Turns the mouse wheel over the page and puts the pointer back."""
    was = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(was))
    x, y, w, h = view.box
    user32.SetCursorPos(int(x + w / 2), int(y + h / 2))
    for _ in range(abs(turns)):
        user32.mouse_event(0x0800, 0, 0, ctypes.c_ulong((120 if turns > 0 else -120) & 0xFFFFFFFF), 0)
        time.sleep(0.004)
    time.sleep(0.03)
    user32.SetCursorPos(was.x, was.y)


def skin(picture):
    """A picture boiled down to its rows, to see how far it was scrolled."""
    wide = picture.shape[1] // 24 * 24
    return picture[:, :wide, 1].reshape(picture.shape[0], 24, -1).mean(2).astype(np.float32)


def scrolled(before, after):
    """How many pixels the page went down (negative: up), or None when it is another picture."""
    if before.shape != after.shape:
        return None
    if np.abs(before - after).mean() < 0.12:
        return 0
    high = before.shape[0]
    a, b = np.diff(before, axis=0), np.diff(after, axis=0)
    size = 2 * high
    match = np.fft.irfft((np.conj(np.fft.rfft(a, size, axis=0)) * np.fft.rfft(b, size, axis=0)).sum(1), size)
    for shift in np.argsort(match)[::-1][:3]:
        shift = int(shift if shift < high else shift - size)
        if abs(shift) > high * 0.8:
            continue
        x, y = (before[:high - shift], after[shift:]) if shift >= 0 else (before[-shift:], after[:high + shift])
        if np.abs(x - y).mean() < 0.35 * np.abs(before - before.mean(0)).mean() + 1.2:
            return shift
    return None


class Paper(QObject):
    """Watches the window in front, on a thread of its own."""

    looked = Signal(object)  # a View
    moved = Signal(int)  # the page went this many pixels down
    lost = Signal()  # another window, or the page cannot be followed: hide the marks

    def __init__(self):
        super().__init__()
        self.view, self.library = None, Library()
        self.wanted, self.ready = threading.Event(), threading.Event()
        self.goal = None  # (page, how far down in points) to scroll to
        self.following = False  # there are marks on the paper
        self.broken = False
        threading.Thread(target=self._run, daemon=True).start()

    def refresh(self):
        self.ready.clear()
        self.wanted.set()

    def now(self, wait=0.9, old=1.2):
        """A fresh View; waits for it a moment."""
        if self.view is None or time.monotonic() - self.view.when > old:
            self.refresh()
            self.ready.wait(wait)
        return self.view

    def go(self, page, down=0.0):
        """Scroll the PDF to this place, in whatever program it is open."""
        self.goal = (page, down)
        self.wanted.set()

    def follow(self, on):
        if on and not self.following:
            self.wanted.set()
        self.following = on

    # ------------------------------------------------------- on its thread
    def _run(self):
        try:
            eyes = Eyes()
        except Exception as exc:
            print(f"paper: {type(exc).__name__}: {exc}")
            self.broken = True
            while True:
                self.wanted.wait()
                self.wanted.clear()
                self.ready.set()
        last, still, window, rolled = None, 0.0, None, 0.0
        while True:
            calm = time.monotonic() - rolled > 1.2  # nothing moves: look less often
            asked = self.wanted.wait((0.08 if calm else 0.02) if self.following else None)
            try:
                if asked:
                    self.wanted.clear()
                    self._look(eyes)
                    if self.goal:
                        self._travel(eyes)
                    last, window = None, self.view and self.view.window
                    self.ready.set()
                if self.following:
                    last, still, window = self._watch(eyes, last, still, window)
                    rolled = still or rolled
            except Exception as exc:
                print(f"paper: {type(exc).__name__}: {exc}")
                self.ready.set()
                time.sleep(0.3)

    def _area(self, front):
        x, y, w, h = front[3]
        top = min(CHROME.get(front[2], 60), h // 3)
        return x + 8, y + top, w - 16, h - top - 8

    def _look(self, eyes):
        front = front_window()
        if front is None:
            self.view = None
            return
        area = self._area(front)
        seen = eyes.read(eyes.grab(area), area[0], area[1])
        words, places, document = seen, {}, None
        if ".pdf" in front[1].lower() or VIEWERS.search(front[1]) or front[2] in CHROME:
            document = self.library.find(front[1])
        if document is not None:
            known = {w.key for w in seen if len(w.key) > 3}
            likely = sorted(range(document.count), key=lambda n: -len(known & {plain(w[0]) for w in document.words(n)}))[:4]
            lies = {n: lie for n in likely if (lie := lay_over(document.words(n), seen))}
            for n in sorted(lies, key=lambda n: -lies[n][3]):  # the surest first; pages do not lie on top of each other
                s, ox, oy, _ = lies[n]
                top, end = oy, oy + s * document.high(n)
                if all(abs(s / q[0] - 1) < 0.03 and (end < q[2] + 20 or top > q[2] + q[0] * document.high(m) - 20) for m, q in places.items()):
                    places[n] = (s, ox, oy)
            if places:
                words = []
                for n in sorted(places):
                    s, ox, oy = places[n]
                    for i, (text, x, y, w, h) in enumerate(document.words(n)):
                        spot = Word(text, ox + s * x, oy + s * y, s * w, s * h, (n, i))
                        if area[1] - 4 <= spot.y and spot.y + spot.h <= area[1] + area[3] + 4:
                            words.append(spot)
            else:
                document = None  # the same name, but this is not what is shown
        self.view = View(front[0], front[1], area, words, document, places)
        self.looked.emit(self.view)

    def _travel(self, eyes):
        """With the mouse wheel, looking after every turn."""
        (page, down), self.goal = self.goal, None
        self.lost.emit()
        for _ in range(14):
            view = self.view
            if view is None or not view.document or not view.places:
                return
            n = view.page() if view.page() is not None else next(iter(view.places))
            s, _, oy = view.places[n]
            away = sum(view.document.high(k) for k in range(min(n, page), max(n, page))) * s * (1 if page > n else -1)
            off = oy + away + down * s - (view.box[1] + view.box[3] * 0.22)
            if page in view.places and abs(off) < view.box[3] * 0.25:
                return
            turns = max(-40, min(40, round(-off / 100) or (-1 if off > 0 else 1)))
            before = view.places
            wheel(view, turns)
            time.sleep(0.30)
            self._look(eyes)
            if self.view and self.view.places == before:
                return  # the end of the document, or a program that does not listen

    def _watch(self, eyes, last, still, window):
        """Between two looks: follow the page while it is scrolled."""
        front = front_window()
        if front is None or front[0] != window:
            if window is not None:
                self.lost.emit()
            if front is not None:
                self.wanted.set()
            time.sleep(0.15)
            return None, 0.0, front and front[0]
        x, y, w, h = self._area(front)
        now = skin(eyes.grab((x + w // 5, y, w * 3 // 5, h)))
        if last is None:
            return now, 0.0, window
        shift = scrolled(last, now)
        if shift == 0:
            if still and time.monotonic() - still > SETTLE_S:
                self.wanted.set()  # it has come to rest: put everything exactly in place
                still = 0.0
            return last, still, window
        if shift is None:
            self.lost.emit()
        else:
            self.moved.emit(shift)
        return now, time.monotonic(), window


# -------------------------------------------------------------- the marks
class Marks:
    """What was marked in which PDF, kept for the next time. The PDF itself is not touched."""

    def __init__(self, file):
        self.file, self.all = Path(file), {}
        try:
            self.all = {k: [m for m in v if {"id", "how"} <= m.keys()] for k, v in json.loads(self.file.read_text(encoding="utf-8")).items()}
        except (OSError, ValueError, AttributeError):
            pass
        self.next = 1 + max([int(m["id"][1:]) for v in self.all.values() for m in v if m["id"][1:].isdigit()] or [0])

    def save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        spare = self.file.with_suffix(".new")
        kept = {k: v for k, v in self.all.items() if v and not k.startswith("window:")}
        spare.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(spare, self.file)

    @staticmethod
    def key(view):
        return str(view.document.path) if view.document else f"window:{view.title}"

    def of(self, view):
        return self.all.get(self.key(view), [])

    def add(self, view, **mark):
        place = [mark.get(k) for k in ("page", "first", "last")] if "page" in mark else mark["words"]
        for old in list(self.of(view)):  # the same thing in the same place: the new one counts
            there = [old.get(k) for k in ("page", "first", "last")] if "page" in old else old["words"]
            if there == place and (old["how"] == "note") == (mark["how"] == "note"):
                self.all[self.key(view)].remove(old)
        mark["id"] = f"p{self.next}"
        self.next += 1
        self.all.setdefault(self.key(view), []).append(mark)
        self.save()
        return mark

    def drop(self, view, words=""):
        before = self.of(view)
        want = set(tokens(words))
        keep = [m for m in before if want and not want & set(tokens(m.get("words", "") + " " + m.get("note", "")))]
        self.all[self.key(view)] = keep
        self.save()
        return [m["id"] for m in before if m not in keep]
