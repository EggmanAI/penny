# penny_sheet.py - the clear sheet that lies on a PDF in another program: highlights and handwriting that stay on the words.
import re

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QFontMetricsF

from penny_board import Board
from penny_marks import Mark
from penny_math import has_math, write
from penny_motion import clock
from penny_paper import find, rows

HAND = "Segoe Print"
PEN = "#1f4fd1"
COLOURS = {"yellow": "#ffd60a", "green": "#39d353", "pink": "#ff5fa2", "blue": "#3fa7ff", "orange": "#ff9f1c", "red": "#f0384a", "purple": "#a86bff"}
HOWS = {"highlight", "underline", "circle", "box", "note"}


def font_of(px):
    font = QFont(HAND)
    font.setPixelSize(max(9, round(px)))
    return font


def wrapped(text, px, wide, font=None):
    """The text in lines no wider than `wide`, and how big that is."""
    font, out = font or font_of(px), []
    metrics = QFontMetricsF(font)

    def long(s):
        return write(s, font).wide if has_math(s) else metrics.horizontalAdvance(s)

    for part in text.split("\n"):
        line = ""
        for word in re.findall(r"\$[^$]*\$\S*|\S+", part):
            if line and long(f"{line} {word}") > wide:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        out.append(line)
    return out, max((long(s) for s in out), default=0.0), len(out) * metrics.lineSpacing()


class Sheet(Board):
    MOST = 600

    def __init__(self):
        super().__init__()
        self.page = QRectF()  # the part of the window where pages are shown
        self.shift = 0.0
        self.away = False  # the PDF is not in front, or is moving too fast
        self.known = {}  # id of a kept mark -> the drawings that make it up

    # ------------------------------------------------------- where things go
    def events(self, view, mark):
        """What to draw for a kept mark, where it is now. Nothing when that part is not on the screen."""
        if view.document and "page" in mark:
            if mark["page"] not in view.places:
                return []
            s, ox, oy = view.places[mark["page"]]
            words = view.stretch(mark["page"], mark["first"], mark["last"])
        else:
            words, s, ox, oy = view.locate(mark["words"]), 1.0, 0.0, 0.0
            if words and mark["how"] == "note":
                ox, oy = words[0].x, words[0].y
        colour, base = COLOURS.get(mark.get("color", ""), mark.get("color") or "#ffd60a"), {"keep": True}
        if mark["how"] == "note":
            n = mark["at"]
            if not view.document and not words or (n.get("side") and view.window is not None):
                return []  # what was written beside the page at the desk has no place in another program
            ink = colour if mark.get("color") else PEN
            out = [{**base, "kind": "text", "hand": n["px"] * s, "text": mark["note"], "at": [ox + n["x"] * s, oy + n["y"] * s], "color": ink}]
            if n.get("side") and words:  # a thin line leads from the words to it
                last = rows(words)[-1]
                out.insert(0, {**base, "kind": "line", "width": 1.6, "color": ink + "88" if ink.startswith("#") else ink,
                               "points": [[last[0] + last[2] + 4, last[1] + last[3] * 0.55], [ox + n["x"] * s - 8, oy + n["y"] * s + n["px"] * s * 0.95]]})
            return out
        if not words:
            return []
        boxes = rows(words)
        if mark["how"] == "highlight":
            return [{**base, "kind": "highlight", "rect": b, "rows": 1, "color": colour} for b in boxes]
        if mark["how"] == "underline":
            return [{**base, "kind": "line", "points": [[b[0] - 2, b[1] + b[3] + 2], [b[0] + b[2] + 2, b[1] + b[3] + 1]],
                     "color": colour, "width": max(2.5, b[3] * 0.13)} for b in boxes]
        x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
        box = [x, y, max(b[0] + b[2] for b in boxes) - x, max(b[1] + b[3] for b in boxes) - y]
        if mark["how"] == "circle":
            px, py = 8 + box[2] * 0.07, 4 + box[3] * 0.18
            box = [box[0] - px, box[1] - py, box[2] + 2 * px, box[3] + 2 * py]
        return [{**base, "kind": "ellipse" if mark["how"] == "circle" else "box", "rect": box, "color": colour, "width": 3.2}]

    def room_for(self, view, words, text, taken=()):
        """A free place for handwriting next to these words: (x, y, size, lines), in screen pixels."""
        line = rows(words)[-1]
        x0, y0, right, bottom = line[0], line[1], line[0] + line[2], line[1] + line[3]
        mine = words[-1].at[0] if words[-1].at else None
        all_words = [w for w in view.words if w.key or len(w.text) > 2]
        on_page = [w for w in all_words if mine is None or (w.at and w.at[0] == mine)]
        edge = max([w.x + w.w for w in on_page] + [right])
        if view.document and mine is not None:
            s, ox, _ = view.places[mine]
            edge = max(edge, ox + s * view.document.wide(mine) - 24 * s)
        edge = min(edge, view.box[0] + view.box[2] - 12)
        tall = sorted(w.h for w in on_page)[len(on_page) // 2] if on_page else line[3]
        blank = next((w for w in all_words if re.fullmatch(r"[_….]{4,}\S{0,2}", w.text) and abs(w.y + w.h / 2 - (y0 + bottom) / 2) < tall
                      and w.x >= x0 - 2), None)
        solid = [QRectF(w.x, w.y + w.h * 0.12, w.w, w.h * 0.72) for w in all_words if w is not blank and not re.fullmatch(r"_+", w.text)]
        solid += list(taken)

        lines_in = [1]

        def free(x, y, w, h):
            spot = QRectF(x, y + h * 0.24 / lines_in[0], w, h - h * 0.46 / lines_in[0]).adjusted(2, 0, -2, 0)  # the ink, not the air around it
            return not any(spot.intersects(s) for s in solid)

        # First on one line, rather a little smaller: a second line would take the place of the next word in a list.
        for size, most in ((0.98, 1), (0.84, 1), (0.74, 1), (0.98, 9), (0.84, 9), (0.72, 9), (0.62, 9)):
            px = max(11.0, min(34.0, tall * size))
            tries = []
            if blank is not None:
                tries.append((blank.x + 3, None, max(blank.w, edge - blank.x) - 6))
            ahead = min([w.x for w in all_words if w.x > right and abs(w.y - y0) < tall * 0.7] + [edge])
            tries.append((right + 12, None, ahead - right - 18))
            tries.append((x0 + 14, bottom + 1, edge - x0 - 16))
            for x, y, wide in tries:
                if wide < px * 5:
                    continue
                lines, w, h = wrapped(text, px, wide)
                if len(lines) > max(most, text.count("\n") + 1):
                    continue
                lines_in[0] = len(lines)
                if y is None:  # on the same line: its middle meets the middle of the print
                    y = (y0 + bottom) / 2 - h / len(lines) * 0.54
                    if len(lines) > 1 and not free(x, y, w, h):
                        continue
                if free(x, y, w, h):
                    return x, y, px, lines
        return None

    # ---------------------------------------------------------- showing them
    def lay(self, view, marks, fresh=()):
        """The marks of this PDF, exactly on their words. `fresh` ones are drawn by hand, the others are simply there."""
        x, y, w, h = view.box
        self.page = QRectF(self.here(x, y), self.here(x + w - 1, y + h - 1))
        self.away, self.shift = False, 0.0
        wanted = {m["id"]: self.events(view, m) for m in marks}
        running = {k for k, v in self.known.items() if any(not m.drawn() for m in v)} if not fresh else set()
        for key in list(self.known):
            if key not in wanted or key not in running:
                gone = self.known.pop(key)
                self.marks = [m for m in self.marks if m not in gone]
                self.todo = [m for m in self.todo if m not in gone]
                if self.hand in gone:
                    self.hand = None
        for key, events in wanted.items():
            if key in self.known:
                continue
            made = []
            for event in events:
                mark = Mark(event["kind"], event, self)
                made.append(mark)
                if key in fresh:
                    self.add(mark)
                else:
                    mark.begun = clock() - 100
                    self.marks.append(mark)
            self.known[key] = made
        if self.marks:
            self.wake()
        self.update()

    def scroll(self, by):
        if not self.away:
            self.shift += by / self.devicePixelRatioF()
            for m in self.marks:
                m.shift = self.shift
            self.update()

    def put_away(self):
        if not self.away:
            self.away = True
            self.update()

    def taken(self):
        return [m.words.box.adjusted(0, m.words.line.lineSpacing() * 0.24, 0, -m.words.line.lineSpacing() * 0.22)
                for m in self.marks if m.kind == "text" and m.words and m.words.box is not None]

    def paint_under(self, p, region):
        p.setClipRegion(region.intersected(self.page.toAlignedRect()), Qt.IntersectClip)

    def paint_mark(self, p, mark):
        if self.away:
            return
        p.save()
        p.translate(0, self.shift)
        mark.paint(p)
        p.restore()

    def paint_over(self, p, region):
        p.setClipping(False)

    def asleep(self):
        return super().asleep()


def kept(view, how, phrase, color="", note=None):
    """A mark as it is kept: by its place in the PDF when that is known, else by its words. None: no such words."""
    mark = {"how": how, "words": phrase, "color": color}
    if view.document:
        spot = None
        for n in sorted(view.places, key=lambda n: n != view.page()):  # what is seen comes first
            if found := find([w[0] for w in view.document.words(n)], phrase, view.document.lines(n)):
                if spot is None or found[2] > spot[3]:
                    spot = n, found[0], found[1], found[2]
        place = spot[:3] if spot else view.document.where(phrase)
        if place is None:
            return None
        mark.update(page=place[0], first=place[1], last=place[2])
    elif not view.locate(phrase):
        return None
    if note is not None:
        mark["note"] = note
    return mark
