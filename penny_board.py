# penny_board.py - drawing on the screen: Penny's own pointer, marks and text, and the user's pen.
import ctypes
import math
from ctypes import wintypes

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QApplication

from penny_figure import Figure
from penny_ink import PLAIN
from penny_look import Floating, user32
from penny_marks import TEXT_FONT, Card, Mark, Pointer
from penny_motion import CREAM, INK, beat, clock, ease_out, faded, plate

user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]

POINT_STAY_S = 9.0
ACT_STAY_S = 1.6
RING_S = 0.65


class Everywhere(Floating):
    """A see-through sheet over all screens."""

    def __init__(self, flags):
        area = QApplication.primaryScreen().virtualGeometry()
        super().__init__(area.width(), area.height(), Qt.WindowDoesNotAcceptFocus | flags)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.move(area.topLeft())

    def cover(self):
        area = QApplication.primaryScreen().virtualGeometry()
        if area.size() != self.size():
            self.setFixedSize(area.size())
        self.move(area.topLeft())

    def here(self, x, y):
        """Screen pixels, as the engine counts them -> this sheet."""
        for screen in QApplication.screens():
            g, k = screen.geometry(), screen.devicePixelRatio()
            if g.x() <= x < g.x() + g.width() * k and g.y() <= y < g.y() + g.height() * k:
                return QPointF(g.x() + (x - g.x()) / k - self.x(), g.y() + (y - g.y()) / k - self.y())
        return QPointF(x - self.x(), y - self.y())

    def screen_at(self, point):
        """The screen a point of this sheet is on, in this sheet's coordinates."""
        screen = QApplication.screenAt((point + QPointF(self.pos())).toPoint()) or QApplication.primaryScreen()
        return QRectF(screen.geometry()).translated(-self.x(), -self.y())

    def main_screen(self, free=False):
        screen = QApplication.primaryScreen()
        return QRectF(screen.availableGeometry() if free else screen.geometry()).translated(-self.x(), -self.y())


class Board(Everywhere):
    """Penny's own pointer, and everything it draws or writes. Clicks pass through it.

    One hand draws: the pointer flies to where a line starts, draws it, and goes on to the next. Only the parts
    that change are painted again, so it keeps up with a fast screen."""

    MOST = 40  # marks at once

    def __init__(self, flags=Qt.WindowTransparentForInput):
        super().__init__(flags)
        self.look = PLAIN  # how ink looks here
        self.on_sound = lambda tool, seconds, long=0.0: None  # a tool is at work
        self.marks = []
        self.todo = []  # marks the pointer still has to draw
        self.hand = None  # the one it is busy with
        self.waited = 0.0
        self.card_top = 70  # lower while timers are showing
        self.pointer = None
        self.rings = []  # (when, where, how big): ripples from a click, or around a place it shows
        self.ring_due = False  # it is on its way to point at something
        self.dirty = []  # what was painted last time, to be wiped
        self.fig_seq = 0  # monotonic id counter for figures without an explicit @id
        self.active_figure = None  # the figure currently receiving figure_part / figure_end
        self.on_figure_change = lambda fig: None  # notified whenever a figure is created or edited

    def warm_up(self):
        """Letters and pictures are slow the very first time: have that behind us before anything is shown."""
        scrap = QImage(400, 300, QImage.Format_ARGB32_Premultiplied)
        p = QPainter(scrap)
        spot = [self.x() + 40, self.y() + 40]
        for kind in ("text", "label", "answer"):
            mark = Mark(kind, {"at": spot, "text": "**Warm** up 123"}, self)
            mark.card = Card(mark, 0, mark.screen) if kind == "answer" else None
            mark.begun = clock() - 0.3
            mark.paint(p)
        figure = Figure({"rect": [*spot, 200, 100], "size": [200, 100], "title": "Warm up"}, self)
        figure.add('<text x="9" y="40" font-size="16" fill="#fff">abc</text>')
        figure.paint(p)
        Pointer(QPointF(50, 50)).paint(p)
        p.end()

    # ------------------------------------------------------------ events
    def show_event(self, event):
        kind = event["kind"]
        if kind == "clear":
            self.wipe()
        elif kind == "erase":
            self.erase(event)
        elif kind == "toast":  # a few words just above the logo
            self.drop_all("toast")
            mark = Mark(kind, {"stay": 2.4, **event}, self)
            area = self.main_screen(free=True)
            mark.words.put(QPointF(area.center().x() - mark.words.size.x() / 2, area.bottom() - 184), area)
            mark.begin()
            self.marks.append(mark)
        elif kind == "figure":
            fig_id = (event.get("id") or "").strip()
            if not fig_id:
                self.fig_seq += 1
                fig_id = f"fig{self.fig_seq}"
            existing = self.find_figure(fig_id, fallback=False)
            if existing is not None:
                self.drop(existing)
            else:
                self.drop_all("figure")
            fig = Figure({**event, "id": fig_id}, self)
            self.marks.insert(0, fig)
            self.active_figure = fig
            self.on_figure_change(fig)
        elif kind == "figure_edit":
            fig = self.find_figure(event.get("id"), fallback=True)
            if fig is not None:
                old_box = fig.bounds()
                action = event.get("action")
                if action == "add":
                    fig.ended = False
                    fig.gone = None
                    fig.touched = clock()
                elif action == "replace":
                    fig.remove_part(event.get("part", ""))
                    fig.ended = False
                elif action == "redraw":
                    fig.redraw_with(event, self)
                    fig.ended = False
                elif action == "move" and "at" in event:
                    fig.move_to(event["at"], self)
                elif action == "resize" and "delta" in event:
                    fig.resize_to(event["delta"][0], event["delta"][1], self)
                elif action == "scale" and "scale" in event:
                    fig.scale_by(event["scale"], self)
                elif action == "place" and "rect" in event:
                    x, y, w, h = event["rect"]
                    fig.resize_to(w, h, self, at_global=(x, y))
                self.active_figure = fig
                self.dirty.extend((old_box, fig.bounds()))
                self.on_figure_change(fig)
        elif kind in ("figure_part", "figure_end"):
            figure = self.active_figure if (self.active_figure in self.marks and self.active_figure.gone is None) else self.find_figure(None, fallback=True)
            if figure is not None:
                if kind == "figure_end":
                    figure.finish()
                    self.on_figure_change(figure)
                else:
                    figure.add(event["svg"])
        elif kind in ("act", "click"):
            spot = self.here(*event["at"])
            self.fly(spot, ACT_STAY_S)
            self.pointer.words = None
            if kind == "click":
                self.rings.append((clock(), spot, 46))
        elif kind == "point":
            mark = Mark(kind, event, self)
            mark.begin()
            self.fly(mark.at, POINT_STAY_S + mark.busy_s())
            self.pointer.words = mark if mark.text else None
            self.ring_due = True
        else:
            self.add(Mark(kind, event, self))
        self.wake()

    def add(self, mark):
        if mark.id:
            for m in [m for m in self.marks if m.id == mark.id]:
                self.drop(m)
        if mark.kind in ("answer", "card"):
            self.drop_all("answer")
            mark.card = Card(mark, self.card_top, mark.screen if mark.at is not None else self.main_screen())
            mark.begin()
        elif mark.start() is None:
            mark.begin()
        else:
            self.todo.append(mark)
        self.marks.append(mark)
        for old in self.marks[:-self.MOST]:
            self.drop(old)

    def erase(self, event):
        x, y, w, h = event.get("rect", (0, 0, 0, 0))
        area = QRectF(self.here(x, y), self.here(x + w, y + h))
        for m in list(self.marks):
            spot = m.anchor()
            if (m.id and m.id == event.get("id")) or ("rect" in event and spot is not None and area.contains(spot)):
                self.drop(m)

    def drop(self, mark):
        mark.vanish()
        self.todo = [m for m in self.todo if m is not mark]
        if self.hand is mark:
            self.hand = None

    def drop_all(self, kind):
        for m in [m for m in self.marks if m.kind == kind]:
            self.drop(m)

    def find_figure(self, fig_id=None, fallback=True):
        """Find a live Figure by id (exact, then case-insensitive), or the latest live one."""
        live = [m for m in self.marks if m.kind == "figure" and m.gone is None]
        if fig_id:
            for m in live:
                if m.id == fig_id:
                    return m
            low = fig_id.lower()
            for m in live:
                if m.id.lower() == low:
                    return m
        if fallback and live:
            if self.active_figure in live:
                return self.active_figure
            return live[0]
        return None

    def figure_notes(self, shown=1280, max_chars=780):
        """Compact summary of live figures (id, title, place, size, parts, labels) within a char budget."""
        live = [m for m in self.marks if m.kind == "figure" and m.gone is None]
        if not live:
            return ""
        per = max(140, max_chars // max(1, min(len(live), 4)))
        items, total = [], 0
        for fig in live[:4]:
            s = fig.summary(self, shown=shown, max_chars=per)
            if total + len(s) + 3 > max_chars and items:
                break
            items.append(s)
            total += len(s) + 3
        return " | ".join(items)

    def notes(self, shown=1280, max_chars=960):
        """What the model needs to know about drawings on the desktop Board (hidden from screenshots)."""
        out = []
        figs = self.figure_notes(shown=shown, max_chars=min(760, max_chars))
        if figs:
            out.append(
                "Your drawings on screen (hidden from screenshot; edit with figure @id add|fix|move|resize|scale|redraw, or clear): "
                + figs
            )
        other = [m for m in self.marks if m.kind not in ("figure", "toast") and m.opacity() > 0]
        if other:
            screen = self.main_screen()
            k = min(1.0, shown / max(1.0, screen.width(), screen.height()))
            bits = []
            for m in other[-8:]:
                b = m.bounds()
                pos = f"{round((b.x() - screen.x()) * k)} {round((b.y() - screen.y()) * k)} {round(b.width() * k)}x{round(b.height() * k)}"
                txt = (getattr(m, "text", "") or "").strip()[:32]
                bits.append(f'{m.kind}({pos}' + (f' "{txt}"' if txt else "") + ")")
            line = "Your other marks on screen (hidden from screenshot): " + "; ".join(bits)
            left = max_chars - sum(len(x) for x in out)
            if left > 60:
                out.append(line[:left])
        return out

    def wipe(self):
        for m in list(self.marks):
            self.drop(m)
        self.active_figure = None
        if self.pointer is not None:
            self.pointer.until = 0.0

    def fly(self, spot, stay):
        if self.pointer is None or self.pointer.shown == 0:
            area = self.screen_at(spot)
            self.pointer = Pointer(QPointF(area.center().x(), area.bottom() - 100))  # she sets off from her place
        self.pointer.set_off(spot)
        self.pointer.until = clock() + stay

    def wake(self):
        if not self.isVisible():
            if not self.marks and self.pointer is None:
                return
            self.cover()
            self.show()
            self.raise_()
        beat().start(self.tick)

    # --------------------------------------------------------- animation
    def tick(self, dt):
        now = clock()
        changed = [m.changing() if m.kind == "figure" else m.bounds() for m in self.marks if m.moving()]
        self.marks = [m for m in self.marks if m.opacity() > 0]
        drawing = self.draw_on(dt)
        for figure in [m for m in self.marks if m.kind == "figure"]:
            if figure.step(dt, self.pointer.at() if self.pointer is not None else None):
                self.on_sound(self.look.tool, figure.lasts, figure.now.long)
            spot = figure.pen_at()
            if spot is not None and self.hand is None:  # it draws the picture too
                drawing = True
                if self.pointer is not None and figure.now is not None:
                    self.pointer.take(self.look.tool, figure.now.ink_colour())
                if self.pointer is None or self.pointer.shown == 0:
                    self.fly(spot, 1.0)
                self.pointer.words, self.pointer.quick = None, 90.0 if figure.drawing() else 26.0 + 5 * len(figure.todo)
                self.pointer.goal, self.pointer.until = spot, now + 1.0
        if self.pointer is not None:
            held = self.hand is not None and self.hand.begun is not None
            if self.pointer.step(dt, now, drawing, held):
                changed.append(self.pointer.bounds())
            if self.ring_due and self.pointer.near() < 4:
                self.ring_due = False
                self.rings += [(now + wait, QPointF(self.pointer.goal), 34) for wait in (0, 0.28)]
        self.rings = [r for r in self.rings if now - r[0] < RING_S]
        changed += [QRectF(at.x() - big - 4, at.y() - big - 4, 2 * big + 8, 2 * big + 8) for _, at, big in self.rings]
        if changed or self.dirty:
            region = QRegion()
            for box in self.dirty + changed:
                region = region.united(box.toAlignedRect().adjusted(-2, -2, 2, 2))
            self.dirty = changed
            self.update(region)
        elif self.asleep():
            beat().stop(self.tick)
            self.pointer = None
            self.hide()

    def asleep(self):
        """Nothing to show: the window can go."""
        return not self.marks and (self.pointer is None or self.pointer.shown == 0)

    def offset(self):
        """How far everything is moved: a page that is scrolled or turned."""
        return QPointF()

    def paint_under(self, p, region):
        pass

    def paint_over(self, p, region):
        pass

    def paint_mark(self, p, mark):
        mark.paint(p)

    def draw_on(self, dt):
        """Moves the hand along. True while it holds the pen."""
        while True:
            if self.hand is None:
                if not self.todo:
                    return False
                self.hand, self.waited = self.todo.pop(0), 0.0
                self.ring_due = False
                self.fly(self.hand.start() + (QPointF() if self.hand.strokes else QPointF(8, 10)), 2.0)
                self.pointer.words = None
                self.pointer.take(self.hand.tool(), self.hand.colour)
            mark = self.hand
            if mark.begun is None:
                self.waited += dt
                hurry = min(1.9, 1 + 0.10 * len(self.todo))  # more to do: a slightly quicker hand
                self.pointer.quick = 16.0 * min(2.2, hurry)
                if self.pointer.near() > 7 and self.waited < 0.55:
                    return bool(mark.strokes)
                mark.begin(min(3.0, hurry))
                if mark.strokes or mark.words:
                    self.on_sound(mark.tool(), mark.draw_s or mark.words.busy_s, mark.length)
            if mark.strokes and not mark.drawn():
                self.pointer.put(mark.tip(), dt)
                self.pointer.until = clock() + 1.2
                return True
            if not mark.strokes and mark.age() < 0.12:
                return False
            self.hand = None
            if not self.todo:  # done: step aside, so nothing is hidden
                self.pointer.goal = self.pointer.at() + QPointF(16, 18)
                self.pointer.take(self.pointer.home)
                self.pointer.until = clock() + 1.4
                return False

    # ---------------------------------------------------------- painting
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        region, moved = e.region(), self.offset()
        if not moved.isNull():
            p.translate(moved)
            region = region.translated(-round(moved.x()), -round(moved.y()))
        self.paint_under(p, region)
        for m in self.marks:
            if region.intersects(m.bounds().toAlignedRect()):
                self.paint_mark(p, m)
        self.paint_over(p, region)
        now = clock()
        p.setOpacity(1.0)
        p.setBrush(Qt.NoBrush)
        for since, at, big in self.rings:
            t = (now - since) / RING_S
            if 0 < t < 1:
                p.setPen(QPen(faded(INK, 0.8 * (1 - t) ** 1.5), 3.2 - 2 * t))
                p.drawEllipse(at, 5 + (big - 5) * ease_out(t), 5 + (big - 5) * ease_out(t))
        if self.pointer is not None and self.pointer.shown > 0:
            self.pointer.paint(p, self.hand.colour if self.hand is not None else None)


class Line:
    """One line of the user's pen. It runs a little behind the mouse, so it is smooth, and thinner where it is fast."""

    def __init__(self, at):
        self.raw = at
        self.points, self.wide = [at], [5.6]
        self.kind, self.edge = "yours", 9  # how far it reaches past its points

    @staticmethod
    def there():
        return True

    def add(self, at):
        last = self.points[-1]
        to = last + (at - last) * 0.55
        far = math.hypot(to.x() - last.x(), to.y() - last.y())
        self.raw = at
        if far >= 0.8:
            self.points.append(to)
            self.wide.append(self.wide[-1] + (max(3.2, 6.6 - far * 0.16) - self.wide[-1]) * 0.22)

    def end(self):
        if self.raw != self.points[-1]:
            self.points.append(self.raw)
            self.wide.append(self.wide[-1])

    def paint(self, p, colour):
        points = self.points + ([self.raw] if self.raw != self.points[-1] else [])
        if len(points) == 1:
            p.setPen(Qt.NoPen)
            p.setBrush(colour)
            p.drawEllipse(points[0], 3.4, 3.4)
            return
        wide = self.wide + [self.wide[-1]] * (len(points) - len(self.wide))
        for ink, extra in ((QColor(40, 0, 20, 60), 3.4), (colour, 0)):
            pen, before = QPen(ink, 1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin), points[0]
            for i in range(1, len(points)):
                after = (points[i] + points[i + 1]) / 2 if i + 1 < len(points) else points[i]
                piece = QPainterPath(before)
                piece.quadTo(points[i], after)
                pen.setWidthF(wide[i] + extra)
                p.strokePath(piece, pen)
                before = after


class Ink(Everywhere):
    """The user's own pen. It is in the model's screenshots, so it can see what was marked."""

    COLOUR = QColor("#ff3d8b")

    def __init__(self, on_finish, on_lines=lambda: None):
        super().__init__(Qt.Widget)
        self.on_finish = on_finish  # right click: done drawing
        self.on_lines = on_lines  # after every line
        self.strokes = []
        self.drawing = False
        self.down = False  # the mouse button is held
        self.done = None  # (how many lines, the picture of them)
        self.setCursor(QCursor(Qt.CrossCursor))

    def showEvent(self, _):
        user32.SetWindowDisplayAffinity(int(self.winId()), 0)

    def let_clicks_through(self, through):
        hwnd = int(self.winId())
        style = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, style | 0x20 if through else style & ~0x20)

    def start(self):
        self.drawing = True
        self.cover()
        self.show()
        self.raise_()
        self.let_clicks_through(False)
        self.update()

    def rest(self):
        """Keep the ink on screen, but give the mouse back."""
        self.drawing = self.down = False
        if self.strokes:
            self.let_clicks_through(True)
            self.update()
        else:
            self.hide()

    def wipe(self):
        self.strokes, self.done = [], None
        self.drawing = self.down = False
        self.hide()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.down = True
            self.strokes.append(Line(e.position()))
            self.update()
        elif e.button() == Qt.RightButton:
            self.on_finish()

    def mouseMoveEvent(self, e):
        if self.drawing and self.strokes and self.down:
            line = self.strokes[-1]
            near = line.points[-4:]
            line.add(e.position())
            near += [e.position(), line.points[-1]]
            xs, ys = [q.x() for q in near], [q.y() for q in near]
            self.update(QRectF(min(xs) - 12, min(ys) - 12, max(xs) - min(xs) + 24, max(ys) - min(ys) + 24).toAlignedRect())

    def mouseReleaseEvent(self, _):
        if self.down and self.strokes:
            self.strokes[-1].end()
            self.on_lines()
        self.down = False
        self.update()

    def finished(self, count):
        """The lines that will not change any more, kept as one picture."""
        if self.done is None or self.done[0] != count:
            k = self.devicePixelRatioF()
            sheet = QImage(self.size() * k, QImage.Format_ARGB32_Premultiplied)
            sheet.setDevicePixelRatio(k)
            sheet.fill(0)
            q = QPainter(sheet)
            q.setRenderHint(QPainter.Antialiasing)
            for line in self.strokes[:count]:
                line.paint(q, self.COLOUR)
            q.end()
            self.done = count, sheet
        return self.done[1]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        if self.drawing:
            p.fillRect(self.rect(), QColor(0, 0, 0, 1))  # invisible, but it catches the mouse
        if still := len(self.strokes) - self.down:
            p.drawImage(QPointF(0, 0), self.finished(still))
        if self.down and self.strokes:
            self.strokes[-1].paint(p, self.COLOUR)
        if self.drawing and not self.strokes:
            screen = self.main_screen()
            p.setFont(QFont(TEXT_FONT, 11, QFont.DemiBold))
            text = "Draw on anything, then ask about it.  Right click: stop"
            wide = QFontMetricsF(p.font()).horizontalAdvance(text) + 36
            box = QRectF(screen.center().x() - wide / 2, screen.top() + 26, wide, 36)
            plate(p, box, 18, faded(self.COLOUR, 0.8))
            p.setPen(CREAM)
            p.drawText(box, Qt.AlignCenter, text)
