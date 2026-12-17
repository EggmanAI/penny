# penny_desk.py - your PDF on a desk of its own: the page big on the left, free board next to it, and everything kept.
import json
import os
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from penny_paper import PDFIUM, View, Word
from penny_tools import Stroke

LEFT, TOP, GAP = 40, 34, 34


class Desk:
    """Where the page lies, in pixels of the desk. Only one page at a time; a long one is scrolled."""

    def __init__(self, document, size, scale):
        self.document, self.size, self.scale = document, size, scale
        self.key, self.images = str(document.path), {}

    def place(self, n):
        """(points to pixels, x, y) of a page."""
        wide = min(self.size.width() * 0.58, 1060)
        s = min(wide / self.document.wide(n), 2.4)
        return s, float(LEFT), float(TOP)

    def sheet(self, n):
        s, x, y = self.place(n)
        return QRectF(x, y, s * self.document.wide(n), s * self.document.high(n))

    def deep(self, n):
        return max(self.size.height(), int(self.sheet(n).bottom() + 60))

    def side(self, n, right):
        """The free board next to the page."""
        left = self.sheet(n).right() + GAP
        return QRectF(left, TOP, max(120.0, right - left), self.deep(n) - TOP - 40)

    def words(self, n):
        s, x, y = self.place(n)
        return [Word(text, x + s * a, y + s * b, s * w, s * h, (n, i)) for i, (text, a, b, w, h) in enumerate(self.document.words(n))]

    def view(self, n):
        """The same as what is read from another program's window, only exact."""
        return View(None, self.document.name, [0, 0, self.size.width(), self.deep(n)], self.words(n), self.document, {n: self.place(n)})

    def page_image(self, n):
        if n not in self.images:
            with PDFIUM:
                picture = self.document.pdf[n].render(scale=self.place(n)[0] * self.scale).to_pil().convert("RGBA")
            image = QImage(picture.tobytes("raw", "BGRA"), picture.width, picture.height, picture.width * 4, QImage.Format_ARGB32).copy()
            if len(self.images) > 6:
                self.images.pop(next(iter(self.images)))
            self.images[n] = image
        return self.images[n]

    def background(self, n, world):
        from PySide6.QtCore import QSize

        picture = world.background(QSize(self.size.width(), self.deep(n)), self.scale)
        p, box = QPainter(picture), self.sheet(n)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setPen(Qt.NoPen)
        for grow, alpha in ((16, 5), (11, 7), (7, 9), (4, 12), (1.5, 18)):  # the page lies a little above the desk
            p.setBrush(QColor(20, 24, 40, alpha))
            p.drawRoundedRect(box.adjusted(-grow, -grow + 5, grow, grow + 5), 4 + grow, 4 + grow)
        p.drawImage(box, self.page_image(n))
        p.end()
        return picture


class Drawer:
    """What you both wrote next to and on a PDF, kept for the next time. The PDF itself is not changed."""

    def __init__(self, file):
        self.file, self.all = Path(file), {}
        try:
            self.all = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    def keep(self, desk, n, yours, marks):
        s, ox, oy = desk.place(n)

        def at(q):
            return [round((q.x() - ox) / s, 2), round((q.y() - oy) / s, 2)]

        def box(r):
            return [*at(r.topLeft()), round(r.width() / s, 2), round(r.height() / s, 2)]

        out = [{"k": "you", "p": [at(q) for q in line.points], "w": [round(w, 1) for w in line.wide], "tool": line.tool, "size": line.size, "ink": line.ink}
               for line in yours]
        for m in marks:
            if getattr(m, "kept_as", None) or m.gone is not None or m.kind in ("toast", "point"):
                continue  # marks on the words themselves are kept by Marks
            if m.kind == "figure":
                out.append({"k": "figure", "rect": box(m.rect), "size": list(m.svg_size), "svg": m.svg_lines, "id": m.id, "title": m.raw_title})
                continue
            item = {"k": m.kind, "color": m.colour.name()}
            if m.text:
                item["text"] = ("# " if m.title else "") + m.text
            if m.kind in ("text", "label", "step") and m.words and m.words.box is not None:
                item["at"] = at(m.words.box.topLeft() if m.kind != "step" else m.at)
            if m.points:
                item["points"] = [at(q) for q in m.points]
            if m.rect is not None:
                item["rect"] = box(m.rect)
            if m.number is not None:
                item["n"] = m.number
            if len(item) > 2:
                out.append(item)
        pages = self.all.setdefault(desk.key, {})
        if out:
            pages[str(n)] = out
        else:
            pages.pop(str(n), None)
            if not pages:
                self.all.pop(desk.key)

    def of(self, desk, n):
        """(your lines, events for hers) in pixels of the desk."""
        s, ox, oy = desk.place(n)

        def at(q):
            return [ox + q[0] * s, oy + q[1] * s]

        yours, events = [], []
        for item in self.all.get(desk.key, {}).get(str(n), []):
            try:
                if item["k"] == "you":
                    points = [QPointF(*at(q)) for q in item["p"]]
                    line = Stroke(points[0], item["tool"], item["size"], item["ink"])
                    line.points, line.raw, line.wide = points, points[-1], item["w"] or [5.6]
                    yours.append(line)
                    continue
                event = {"kind": item["k"], **{k: item[k] for k in ("text", "color", "n", "id", "title", "size", "svg") if k in item}, "stay": 1e9}
                if "at" in item:
                    event["at"] = at(item["at"])
                if "points" in item:
                    event["points"] = [at(q) for q in item["points"]]
                if "rect" in item:
                    x, y, w, h = item["rect"]
                    event["rect"] = [*at((x, y)), w * s, h * s]
                events.append(event)
            except (KeyError, IndexError, TypeError):
                continue
        return yours, events

    def save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        spare = self.file.with_suffix(".new")
        spare.write_text(json.dumps(self.all, ensure_ascii=False), encoding="utf-8")
        os.replace(spare, self.file)
