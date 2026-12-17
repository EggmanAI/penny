# penny_marks.py - what Penny puts on the screen: hand-drawn lines, labels, cards, and the pointer that draws them.
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QAbstractTextDocumentLayout, QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath,
    QPalette, QPen, QRadialGradient, QTextDocument)
from PySide6.QtWidgets import QApplication

from penny_character import LEAD, paint_chalk, paint_eraser, paint_highlighter, paint_penny
from penny_ink import PLAIN
from penny_math import has_math, plain, write
from penny_motion import (
    CREAM, INK, NIGHT, Glide, clock, ease, ease_out, faded, plate, pop, ribbon, sample, shadow)
from penny_themes import current_theme

NAMED = {
    "red": "#ee4b4b", "orange": "#f5892f", "yellow": "#f7c948", "green": "#3fb872", "mint": "#6fd6b4",
    "teal": "#2fb5a6", "cyan": "#4fc4e0", "blue": "#4a90e2", "indigo": "#6a78e8", "purple": "#a27be0",
    "pink": "#ec6ba5", "brown": "#b08560", "gray": "#a8a49a", "white": "#ffffff", "black": "#1b1a18",
}
DEFAULT = INK.name()
TEXT_FONT = "Segoe UI Variable Text"
LETTERS_PER_S = 30
STAY_S = 14.0
FADE_S = 0.45
ROUND = ("box", "ellipse", "circle")
LINES = (*ROUND, "arrow", "line", "pen", "stroke", "marker", "highlight")  # what the pointer draws by hand


def colour_of(name):
    value = NAMED.get(name, name) if name else current_theme()["palette"].get("default_ink", DEFAULT)
    if len(value) == 9:  # #RRGGBBAA; Qt wants the alpha first
        value = "#" + value[7:] + value[1:7]
    return QColor(value)


def smooth(points):
    """A soft curve through points."""
    path = QPainterPath(points[0])
    for i in range(1, len(points) - 1):
        path.quadTo(points[i], (points[i] + points[i + 1]) / 2)
    path.lineTo(points[-1])
    return path


class Mark:
    """One drawing. Lines wait until the pointer is there to draw them; `begun` is when that was."""

    def __init__(self, kind, event, board):
        self.kind, self.id = kind, event.get("id")
        self.text = event.get("text", "")
        self.look = getattr(board, "look", PLAIN)
        self.colour = colour_of(event.get("color") or ("yellow" if kind in ("marker", "highlight") else None))
        if self.look.inks:
            self.colour = self.look.named(event.get("color") or ("main" if kind in ("text", "label", "answer", "card") else "yellow"),
                                          self.look.fit(self.colour))
            if kind in ("marker", "highlight") and not self.look.dark:
                self.colour = colour_of(event.get("color") or "yellow")  # on paper a highlighter is bright
        self.width = event.get("width", 4.5)
        self.number = event.get("n")
        self.straight = event.get("straight", False)
        self.begun = None
        self.gone = None  # when it starts to fade
        self.points = [board.here(*p) for p in event.get("points", ())]
        self.rect = None
        if "rect" in event:
            x, y, w, h = event["rect"]
            self.rect = QRectF(board.here(x, y), board.here(x + w - 0.01, y + h - 0.01))
            if kind in ROUND:
                self.rect = self.rect.adjusted(-6, -6, 6, 6)
        self.at = board.here(*event["at"]) if "at" in event else None
        self.screen = board.screen_at(self.rect.center() if self.rect is not None else (self.points or [self.at or QPointF()])[0])
        self.tag = None  # where its label goes
        self.title = False
        self.strokes = []  # (points, how long): one after another, the pen lifted in between
        self.rows = event.get("rows")  # how many lines of text a highlight covers, when that is known
        self.shift = 0.0  # how far the page under it was scrolled since
        self.hand = event.get("hand")  # written by hand on paper, this many pixels high
        self.draw_again()
        self.words = Words(self) if self.text and kind not in ("answer", "card") else None
        self.card = None
        self.stay_s = float("inf") if event.get("keep") else event.get("stay") or max(STAY_S, 6 + len(self.text) / 12)

    # ----------------------------------------------------------- its lines
    def draw_again(self):
        if self.kind in LINES:
            self.strokes = [(sample(path, 4 if path.length() < 400 else 6), path.length()) for path in self.lines()]
        self.length = sum(long for _, long in self.strokes)
        self.draw_s = min(1.35, max(0.45, 0.36 + self.length / 1400)) if self.strokes else 0.0

    def lines(self):
        if self.kind in ROUND and self.rect is not None:
            self.tag = QPointF(self.rect.left(), self.rect.top() - (42 if self.kind == "box" else 50))
            if self.tag.y() < self.screen.top() + 4:
                self.tag = QPointF(self.rect.left(), self.rect.bottom() + 10)
            return [self.box() if self.kind == "box" else self.loop()]
        if self.kind == "highlight" and (self.rect is not None or self.at is not None):
            return self.swipes()
        if self.kind == "arrow" and (len(self.points) > 1 or self.at is not None):
            return self.arrow()
        return [smooth(self.points)] if len(self.points) > 1 else []

    def swipes(self):
        """A highlighter over a piece of text: one broad swipe for every line of it."""
        r = self.rect.adjusted(-4, -1, 6, 1)
        rows = self.rows or max(1, round(r.height() / 34))
        self.width = r.height() / rows * (1.0 if rows == 1 else 0.94)
        self.tag = QPointF(r.left(), r.top() - 42 if r.top() - 46 > self.screen.top() else r.bottom() + 8)
        out, inset = [], min(self.width, r.width()) * 0.16
        for i in range(rows):
            y = r.top() + r.height() * (i + 0.5) / rows
            path = QPainterPath(QPointF(r.left() + inset, y + 0.6))
            path.cubicTo(QPointF(r.left() + r.width() * 0.3, y - 1.4), QPointF(r.left() + r.width() * 0.7, y + 1.6),
                         QPointF(r.right() - inset, y - 0.5))
            out.append(path)
        return out

    def box(self):
        path = QPainterPath()
        path.addRoundedRect(self.rect, 11, 11)
        return path

    def loop(self):
        """The way a hand circles something: round, a little past the start, never quite closed."""
        c, rx, ry, path = self.rect.center(), self.rect.width() / 2, self.rect.height() / 2, QPainterPath()
        for i in range(97):
            t = i / 96
            a, wide = math.radians(-118 + 385 * t), 0.985 + 0.055 * t
            spot = QPointF(c.x() + math.cos(a) * (rx * wide + 2), c.y() + math.sin(a) * (ry * wide + 2))
            path.lineTo(spot) if i else path.moveTo(spot)
        return path

    def arrow(self):
        if len(self.points) > 1:
            a, b = self.points[0], self.points[-1]
        else:  # at an element: come in from below, or from above near the bottom
            down = 110 if self.at.y() + 150 < self.screen.bottom() else -110
            a, b = self.at + QPointF(-90, down), self.at + QPointF(-4, 6 if down > 0 else -6)
        across = b - a
        middle = (a + b) / 2 + QPointF(-across.y(), across.x()) * (0 if self.straight else 0.16)
        shaft = QPainterPath(a)
        shaft.quadTo(middle, b)
        end = b - middle
        angle, size = math.atan2(end.y(), end.x()), min(22.0, 10 + math.hypot(across.x(), across.y()) * 0.07)
        wings = [b + QPointF(math.cos(angle + side), math.sin(angle + side)) * size for side in (2.58, -2.58)]
        head = QPainterPath(wings[0])
        head.lineTo(b)
        head.lineTo(wings[1])
        self.tag = a + QPointF(-10, 14 if a.y() > b.y() else -46)
        return [shaft, head]

    def shares(self):
        """How far each of its lines is drawn, 0..1."""
        done, out = ease(self.age() / self.draw_s) * self.length if self.begun else 0.0, []
        for _, long in self.strokes:
            out.append(max(0.0, min(1.0, done / max(1.0, long))))
            done -= long
        return out

    def tip(self):
        """Where the pen is."""
        for (points, _), share in reversed(list(zip(self.strokes, self.shares()))):
            if share > 0:
                at = share * (len(points) - 1)
                i = min(int(at), len(points) - 2)
                return points[i] + (points[i + 1] - points[i]) * (at - i)
        return self.start()

    def start(self):
        """Where the pointer has to be to begin."""
        return self.strokes[0][0][0] if self.strokes else self.at

    def anchor(self):
        return self.points[-1] if self.points else self.rect.center() if self.rect is not None else self.at

    # ---------------------------------------------------------------- time
    def begin(self, faster=1.0):
        self.begun = clock()
        self.draw_s /= faster

    def there(self):
        """Is there anything of it to be seen yet?"""
        return self.begun is not None

    def age(self):
        return max(0.0, clock() - self.begun) if self.begun else 0.0

    def drawn(self):
        return self.begun is not None and self.age() >= self.draw_s

    def opacity(self):
        now = clock()
        if self.gone is None and self.begun and self.age() > self.stay_s - FADE_S:
            self.gone = now
        return 1.0 if self.gone is None else max(0.0, 1 - (now - self.gone) / FADE_S)

    def vanish(self):
        self.gone = self.gone or clock()

    def busy_s(self):
        """How long it keeps changing."""
        return self.draw_s + (self.words.busy_s if self.words else 0.4) + (self.card.busy_s if self.card else 0)

    def moving(self):
        return self.begun is None or self.gone is not None or self.age() < self.busy_s() + 0.15

    def bounds(self):
        """Everything it covers on the sheet."""
        box = QRectF()
        for points, _ in self.strokes:
            xs, ys = [q.x() for q in points], [q.y() for q in points]
            box = box.united(QRectF(min(xs) - 16, min(ys) - 16, max(xs) - min(xs) + 32, max(ys) - min(ys) + 32))
        if self.card:
            box = box.united(self.card.box.adjusted(-34, -34, 34, 46))
        if self.words and self.words.box is not None:
            box = box.united(self.words.box.adjusted(-26, -26, 26, 32))
        if self.kind == "step" and self.at is not None:
            box = box.united(QRectF(self.at.x() - 34, self.at.y() - 34, 68, 72))
        return box.translated(0, self.shift) if self.shift else box

    # ------------------------------------------------------------ painting
    def paint(self, p):
        if self.begun is None:
            return
        whole = self.opacity()
        p.setOpacity(whole)
        if self.card:
            self.card.paint(p, self.age(), whole)
            return
        if self.kind == "step":
            self.paint_step(p)
        elif self.strokes:
            self.paint_lines(p)
        if self.words and self.words.box is not None:
            self.words.paint(p, self.age() - self.draw_s * 0.75, whole)

    def paint_lines(self, p):
        if self.kind in ROUND:
            inside = QPainterPath()
            inside.addRoundedRect(self.rect, 11, 11) if self.kind == "box" else inside.addEllipse(self.rect)
            p.fillPath(inside, faded(self.colour, 0.11 * ease((self.age() - self.draw_s * 0.5) / 0.4)))
        for (points, _), share in zip(self.strokes, self.shares()):
            if share <= 0:
                continue
            if self.kind in ("marker", "highlight"):  # broad, flat, see-through, square at the ends
                self.paint_swipe(p, points, share)
                continue
            ink, tip = ribbon(points, self.width, share, taper=0 if self.kind == "box" else 26)
            if not self.look.inks:
                p.strokePath(ink.translated(0, 1.4), QPen(QColor(30, 18, 8, 44), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.fillPath(ink, self.colour)
            if share < 1:  # fresh ink shines
                shine = QRadialGradient(tip, 15)
                shine.setColorAt(0, faded(self.colour, 0.55))
                shine.setColorAt(1, faded(self.colour, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(shine)
                p.drawEllipse(tip, 15, 15)

    def paint_swipe(self, p, points, share):
        wide, n = max(15, self.width), share * (len(points) - 1)
        done = points[:int(n) + 1] + ([points[int(n)] + (points[int(n) + 1] - points[int(n)]) * (n - int(n))] if n > int(n) else [])
        if len(done) < 2:
            return
        path = QPainterPath(done[0])
        for q in done[1:]:
            path.lineTo(q)
        deep = 0.46 if self.look.inks else 0.38
        p.strokePath(path, QPen(faded(self.colour, deep), wide, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
        # Felt leaves a darker, wetter edge.
        p.strokePath(path, QPen(faded(self.colour, 0.10), wide * 0.82, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))

    def tool(self):
        """What she takes in her hand for it."""
        if self.kind in ("marker", "highlight"):
            return "highlighter"
        return self.look.tool

    def paint_step(self, p):
        grow = pop(self.age() / 0.34)
        if grow <= 0:
            return
        p.save()
        p.translate(self.at)
        p.scale(grow, grow)
        if self.look.inks:  # a number in a ring
            p.setPen(QPen(self.colour, 3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(0, 0), 19, 19)
            font = QFont(self.look.family)
            font.setPixelSize(23)
            p.setFont(font)
            p.drawText(QRectF(-19, -20, 38, 38), Qt.AlignCenter, str(self.number))
            p.restore()
            return
        p.setPen(Qt.NoPen)
        for extra, alpha in ((5, 0.07), (3, 0.10), (1.4, 0.16)):
            p.setBrush(QColor.fromRgbF(0.1, 0.06, 0.03, alpha))
            p.drawEllipse(QPointF(0, 2), 15.5 + extra, 15.5 + extra)
        p.setBrush(CREAM)
        p.drawEllipse(QPointF(0, 0), 15.5, 15.5)
        p.setBrush(self.colour)
        p.drawEllipse(QPointF(0, 0), 13.5, 13.5)
        p.setFont(QFont(TEXT_FONT, 11, QFont.Bold))
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(-16, -16.5, 32, 32), Qt.AlignCenter, str(self.number))
        p.restore()


class Words:
    """A label, or big bare letters for `text`. It opens, then the words flow in."""

    SOFT = 46.0  # how wide the soft edge of the flow is

    def __init__(self, mark):
        self.kind, self.colour, self.screen = mark.kind, mark.colour, mark.screen
        self.big = mark.kind == "text"
        self.bare = bool(mark.look.inks) and mark.kind != "toast"  # chalk needs no label around it
        self.font = QFont(TEXT_FONT, 19 if self.big else 11, QFont.Bold if self.big else QFont.DemiBold)
        if self.bare:
            self.font = QFont(mark.look.family)
            title = mark.title = self.big and mark.text.startswith("# ")
            mark.text = mark.text[2:] if title else mark.text
            self.font.setBold(mark.look.bold)
            self.font.setPixelSize(round((46 if title else 30 if self.big else 24) * mark.look.letters))
        if mark.hand:
            self.bare = True
            self.font = QFont("Segoe Print")
            self.font.setPixelSize(max(9, round(mark.hand)))
        self.line = QFontMetricsF(self.font)
        self.rows = mark.text.split("\n")
        self.maths = [write(row, self.font) if has_math(row) else None for row in self.rows]  # set like on paper
        self.wide = [m.wide if m else self.line.horizontalAdvance(row) for m, row in zip(self.maths, self.rows)]
        self.base, y = [], 0.0  # where each row stands
        for m in self.maths:
            y += max(self.line.ascent(), m.up + self.line.descent() * 0.6) if m else self.line.ascent()
            self.base.append(y)
            y += max(self.line.lineSpacing() - self.line.ascent(), m.down + self.line.descent() * 0.6) if m else self.line.lineSpacing() - self.line.ascent()
        self.tall = y
        self.pad = QPointF(0, 0) if self.big or self.bare else QPointF(13, 7)
        self.size = QPointF(max(self.wide) + 2 * self.pad.x(), self.tall + 2 * self.pad.y())
        self.busy_s = 0.25 + min(2.4, len(mark.text) / LETTERS_PER_S)
        self.box = None
        at = mark.tag if mark.strokes else mark.at
        if mark.kind == "step" and at is not None:
            at = at + QPointF(31 if self.bare else 24, -self.size.y() / 2)
        if at is not None:
            self.put(at)

    def put(self, at, screen=None):
        area = (screen or self.screen).adjusted(10, 10, -10, -10)
        self.box = QRectF(min(max(at.x(), area.left()), area.right() - self.size.x()),
                          min(max(at.y(), area.top()), area.bottom() - self.size.y()), self.size.x(), self.size.y())

    def paint(self, p, age, whole):
        if age <= 0:
            return
        p.save()
        if not self.big and not self.bare:
            opened = ease_out(age / 0.22)
            p.setOpacity(whole * opened)
            corner = self.box.topLeft() + QPointF(0, self.box.height() / 2)
            p.translate(corner)
            p.scale(0.90 + 0.10 * opened, 0.90 + 0.10 * opened)
            p.translate(-corner)
            shadow(p, self.box, 11, 18, 0.30)
            p.setPen(QPen(faded(self.colour, 0.75), 1.3))
            p.setBrush(faded(NIGHT, 0.97))
            p.drawRoundedRect(self.box, 11, 11)
        p.setFont(self.font)
        front = (sum(self.wide) + self.SOFT) * ease_out((age - 0.05) / max(0.05, self.busy_s - 0.1))
        if self.kind == "toast":
            front = 1e9  # simply there
        ink = self.colour if self.bare or (self.big and self.colour != QColor(DEFAULT)) else CREAM
        for i, row in enumerate(self.rows):
            if front > 0:
                at = self.box.topLeft() + self.pad + QPointF(0, self.base[i])
                self.paint_row(p, at, self.maths[i] or row, ink, front if front < self.wide[i] + self.SOFT else None)
            front -= self.wide[i]
        p.restore()

    def paint_row(self, p, at, row, ink, front):
        """The words come in from the left, up to `front`, with a soft edge."""
        def flow(colour):
            if front is None:
                return QBrush(colour)
            fade = QLinearGradient(at.x() + front - self.SOFT, 0, at.x() + front, 0)
            fade.setColorAt(0, colour)
            fade.setColorAt(1, faded(colour, 0))
            return QBrush(fade)

        if not isinstance(row, str) and (self.bare or not self.big):
            p.fillPath(row.path.translated(at), flow(ink))
            return
        if not self.big or self.bare:
            p.setPen(QPen(flow(ink), 1))
            p.drawText(at, row)
            return
        path = QPainterPath()
        path.addText(at, self.font, row) if isinstance(row, str) else path.addPath(row.path.translated(at))
        p.strokePath(path, QPen(flow(QColor(28, 20, 14, 215)), 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.fillPath(path, flow(ink))


class Card:
    """A written answer, laid out once. It unrolls from the top."""

    WIDE, EDGE = 400, 90.0

    def __init__(self, mark, top, area):
        doc = QTextDocument()
        self.bare = bool(mark.look.inks)  # written straight onto the board
        font = QFont(mark.look.family if self.bare else TEXT_FONT, 11)
        if self.bare:
            font.setPixelSize(25)
            font.setBold(mark.look.bold)
            self.WIDE = min(760, int(area.width()) - 60)
        doc.setDefaultFont(font)
        doc.setDocumentMargin(0)
        doc.setMarkdown(plain(mark.text))
        doc.setTextWidth(self.WIDE)
        self.tall = min(doc.size().height(), area.height() - 100)
        self.busy_s = 0.35 + min(1.5, self.tall / 420)
        self.box = QRectF(0, 0, min(self.WIDE, doc.idealWidth() + 2) + 44, self.tall + 38)
        corner = mark.at if mark.at is not None else QPointF(area.right() - self.box.width() - 26, area.top() + top)
        self.box.moveTo(round(min(max(corner.x(), area.left() + 10), area.right() - self.box.width() - 10)),
                        round(min(max(corner.y(), area.top() + 10), area.bottom() - self.box.height() - 10)))
        k = QApplication.primaryScreen().devicePixelRatio()
        self.page = QImage(int((self.WIDE + 4) * k), max(1, int(self.tall * k)), QImage.Format_ARGB32_Premultiplied)
        self.page.setDevicePixelRatio(k)
        self.page.fill(0)
        p = QPainter(self.page)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        look = QAbstractTextDocumentLayout.PaintContext()
        look.palette.setColor(QPalette.Text, QColor(mark.look.inks["main"]) if self.bare else CREAM)
        look.palette.setColor(QPalette.Link, QColor("#8fb8ff"))
        doc.documentLayout().draw(p, look)
        p.end()

    def paint(self, p, age, whole):
        opened = ease_out(age / 0.32)
        p.save()
        p.setOpacity(whole * opened)
        p.translate(0, 12 * (1 - opened))
        if not self.bare:
            plate(p, self.box, 18)
        page, front = self.page, (self.tall + self.EDGE) * ease((age - 0.12) / max(0.1, self.busy_s - 0.1))
        if front < self.tall + self.EDGE - 1:
            page = QImage(self.page)
            q = QPainter(page)
            q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            fade = QLinearGradient(0, front - self.EDGE, 0, front)
            fade.setColorAt(0, QColor(0, 0, 0, 255))
            fade.setColorAt(1, QColor(0, 0, 0, 0))
            q.fillRect(QRectF(0, 0, self.WIDE + 4, self.tall), fade)
            q.end()
        p.drawImage(self.box.topLeft() + QPointF(22, 19), page)
        p.restore()


class Pointer(Glide):
    """Penny on her way: she leans into it like something with weight, and her tip is where the ink comes out."""

    def __init__(self, at):
        super().__init__(at)
        self.goal = QPointF(at)
        self.lean = 24.0  # degrees
        self.pen = 0.0  # 1 = busy drawing
        self.shown = 0.0
        self.until = 0.0  # when she goes home
        self.words = None  # a Mark whose label travels with her
        self.age, self.eyes = 0.0, 1.0
        self.home = "pencil"  # what she is when there is nothing to do
        self.tool, self.colour = "pencil", None  # what she is now, and its colour
        self.swap, self.was = 1.0, "pencil"  # 0..1, on the way from one to the next
        self.rub = 0.0

    def set_off(self, spot):
        self.goal = QPointF(spot)
        if math.hypot(self.vx, self.vy) < 400:
            self.swing(self.goal)

    def take(self, tool, colour=None):
        """Another tool: a quick twirl, and she is it."""
        if tool != self.tool:
            self.was, self.tool, self.swap = self.tool, tool, 0.0
        self.colour = colour or self.colour

    def near(self):
        return math.hypot(self.goal.x() - self.x, self.goal.y() - self.y)

    def put(self, at, dt):
        super().put(at, dt)
        self.goal = self.at()

    def step(self, dt, now, drawing, held):
        """True when she looks different from a moment ago."""
        before = self.shown, self.pen, self.lean, self.x, self.y, self.eyes, self.swap
        self.swap = min(1.0, self.swap + dt * 4.6)
        self.age += dt
        self.shown = min(1.0, self.shown + dt * 7) if now < self.until else max(0.0, self.shown - dt * 4)
        if not held:
            super().step(self.goal, dt)
            if not drawing:
                self.quick += (13.0 - self.quick) * min(1.0, dt * 8)
        self.pen += ((1.0 if drawing else 0.0) - self.pen) * (1 - math.exp(-dt * 16))
        # Drawing, she swings with the line; flying, she leans into the way.
        aim = 34 + max(-12.0, min(12.0, self.vx * 0.012)) if drawing else 26 + max(-30.0, min(30.0, self.vx * 0.02))
        if self.tool == "eraser":
            self.rub += dt * (26 if drawing else 0)
            aim = 10 * math.sin(self.rub * 0.5) if drawing else 0.0
        elif self.tool == "highlighter" and drawing:
            aim = 24.0  # steady: it is pulled along, not swung
        self.lean += (aim - self.lean) * (1 - math.exp(-dt * 12))
        self.eyes += ((0.0 if self.age % 3.7 < 0.11 else 1.0) - self.eyes) * (1 - math.exp(-dt * 55))
        if self.words is not None:
            self.words.words.put(self.at() + QPointF(20, 16))
        after = self.shown, self.pen, self.lean, self.x, self.y, self.eyes, self.swap
        return (max(abs(a - b) for a, b in zip(before, after)) > 0.002
                or bool(self.words and self.words.begun and self.words.age() < self.words.busy_s() + 0.3))

    def bounds(self):
        box = QRectF(self.x - 62, self.y - 66, 124, 82)
        if self.words is not None and self.words.words.box is not None:
            box = box.united(self.words.words.box.adjusted(-26, -26, 26, 32))
        return box

    def paint(self, p, ink=None):
        shown = ease(self.shown)
        if self.words is not None:
            self.words.words.paint(p, self.words.age() - 0.15, shown)
        speed = max(1.0, math.hypot(self.vx, self.vy))
        gaze = (self.vx / speed, self.vy / speed) if speed > 60 else (0.0, 0.9)  # she looks where she goes, or at her tip
        p.save()
        p.setOpacity(shown)
        p.translate(self.at())
        turn = ease(self.swap)
        tool = self.tool if turn > 0.5 else self.was
        size = (0.7 + 0.3 * shown) * (1 - 0.55 * math.sin(math.pi * turn))
        p.rotate(self.lean + 360 * turn * (turn < 1))
        p.scale(size, size)
        ink = ink or self.colour
        if tool == "chalk":
            paint_chalk(p, ink or CREAM, self.eyes, gaze, (self.age * 0.02) % 1)
        elif tool == "highlighter":
            paint_highlighter(p, ink or QColor(NAMED["yellow"]), self.eyes, gaze)
        elif tool == "eraser":
            paint_eraser(p, self.eyes, gaze, 1.6 * abs(math.sin(self.rub)) * self.pen)
        else:
            painter_fn = current_theme().get("paint_pointer")
            if callable(painter_fn):
                painter_fn(p, ink=ink or LEAD)
            else:
                paint_penny(p, 48, 14, ink=ink or LEAD)
        p.restore()
