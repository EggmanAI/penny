# penny_tools.py - what lies next to the board for you: pen, marker, eraser, colours, pages, and how the board looks.
import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from penny_board import Line
from penny_motion import faded

SIZES = (0.65, 1.0, 1.9)
LETTERS = {"small": 0.85, "normal": 1.0, "large": 1.25}
INKS = ("main", "red", "orange", "yellow", "green", "blue", "purple", "pink")
TIPS = {"pen": "Pen", "marker": "Highlighter", "eraser": "Eraser: rub over what should go", "size": "Thickness", "undo": "Undo (Ctrl+Z)",
        "clear": "Clear this page", "back": "Page before", "next": "Next page", "new": "New page", "style": "Change the board",
        "save": "Save as PDF", "leave": "Close (Esc)"}


class Stroke(Line):
    """A line of your pen or highlighter."""

    def __init__(self, at, tool="pen", size=1.0, ink="main"):
        super().__init__(at)
        self.tool, self.size, self.ink = tool, size, ink
        self.edge = 9 + (14 * size if tool == "marker" else 4 * size)  # how far it reaches past its points

    def paint(self, p, colour):
        points = self.points + ([self.raw] if self.raw != self.points[-1] else [])
        if self.tool == "marker":
            path = QPainterPath(points[0])
            for q in points[1:] or [points[0] + QPointF(1, 0)]:
                path.lineTo(q)
            p.strokePath(path, QPen(faded(colour, 0.34), 22 * self.size, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
            return
        if len(points) == 1:
            p.setPen(Qt.NoPen)
            p.setBrush(colour)
            p.drawEllipse(points[0], 3.0 * self.size, 3.0 * self.size)
            return
        wide = self.wide + [self.wide[-1]] * (len(points) - len(self.wide))
        pen, before = QPen(colour, 1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin), points[0]
        for i in range(1, len(points)):
            after = (points[i] + points[i + 1]) / 2 if i + 1 < len(points) else points[i]
            piece = QPainterPath(before)
            piece.quadTo(points[i], after)
            pen.setWidthF(wide[i] * 0.82 * self.size)
            p.strokePath(piece, pen)
            before = after

    def near(self, at, reach):
        """Does the eraser touch it?"""
        reach += (11 if self.tool == "marker" else 2) * self.size
        return any(math.hypot(q.x() - at.x(), q.y() - at.y()) < reach + 4 for q in self.points)


def icon(p, name, box, ink):
    """Small line drawings, all with the same pen."""
    c, u = box.center(), box.width() / 24
    p.save()
    p.translate(c)
    p.scale(u, u)
    p.setPen(QPen(ink, 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()

    def go(*points, close=False):
        path.moveTo(*points[0])
        for q in points[1:]:
            path.lineTo(*q)
        if close:
            path.closeSubpath()

    if name == "pen":
        go((-8, 8), (-6.4, 2.6), (4, -7.8), (7.8, -4), (-2.6, 6.4), close=True)
        go((1.4, -5.2), (5.2, -1.4))
    elif name == "marker":
        go((-3, 3), (-5.4, 0.6), (3.6, -8.4), (8.4, -3.6), (-0.6, 5.4), (-3, 3))
        go((-5.4, 0.6), (-7.6, 6.4), (-0.6, 5.4))
        go((-8, 9.4), (4, 9.4))
    elif name == "eraser":
        go((-8, 2.4), (1.4, -7), (7.6, -0.8), (0, 6.8), (-3.6, 6.8), close=True)
        go((-3.6, -2), (2.6, 4.2))
        go((-2, 9), (8, 9))
    elif name == "undo":
        path.moveTo(-7, -2.5)
        path.lineTo(2.4, -2.5)
        path.cubicTo(8.6, -2.5, 8.6, 6.5, 2.4, 6.5)
        path.lineTo(-2, 6.5)
        go((-3.2, -6.4), (-7, -2.5), (-3.2, 1.4))
    elif name == "clear":
        go((-7, -5.4), (7, -5.4))
        go((-2.6, -5.4), (-2, -8), (2, -8), (2.6, -5.4))
        go((-5.4, -5.4), (-4.4, 8), (4.4, 8), (5.4, -5.4))
        go((-1.6, -1.6), (-1.2, 4.4))
        go((1.6, -1.6), (1.2, 4.4))
    elif name == "back":
        go((2.6, -5.6), (-3, 0), (2.6, 5.6))
    elif name == "next":
        go((-2.6, -5.6), (3, 0), (-2.6, 5.6))
    elif name == "new":
        go((0, -6), (0, 6))
        go((-6, 0), (6, 0))
    elif name == "style":
        for y, x in ((-5.4, 2.6), (0, -3), (5.4, 3.6)):
            go((-8, y), (x - 2.4, y))
            go((x + 2.4, y), (8, y))
            path.addEllipse(QPointF(x, y), 2.3, 2.3)
    elif name == "save":
        go((0, -8), (0, 3))
        go((-4.4, -1.2), (0, 3.2), (4.4, -1.2))
        go((-8, 4), (-8, 8), (8, 8), (8, 4))
    elif name == "leave":
        go((-5.6, -5.6), (5.6, 5.6))
        go((5.6, -5.6), (-5.6, 5.6))
    p.drawPath(path)
    p.restore()


class Plate(QWidget):
    """A small panel that lies on the board, with things to press."""

    def __init__(self, stage):
        super().__init__(stage)
        self.stage, self.over = stage, None
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def shades(self):
        """(plate, rim, ink, quiet, chosen) to go with the board."""
        if self.stage.world is not None and self.stage.world.dark:
            return QColor(34, 37, 48, 238), QColor(255, 255, 255, 26), QColor("#f1f2f6"), QColor("#9aa1b3"), QColor(255, 255, 255, 34)
        return QColor(255, 255, 255, 246), QColor(20, 26, 44, 30), QColor("#232838"), QColor("#727a8c"), QColor(35, 96, 232, 30)

    def paint_plate(self, p):
        plate, rim, *_ = self.shades()
        box = QRectF(self.rect()).adjusted(5, 4, -5, -8)
        p.setPen(Qt.NoPen)
        for grow, alpha in ((4, 7), (2.5, 11), (1, 15)):
            p.setBrush(QColor(10, 14, 28, alpha))
            p.drawRoundedRect(box.adjusted(-grow, -grow + 2, grow, grow + 2), 18 + grow, 18 + grow)
        p.setBrush(plate)
        p.setPen(QPen(rim, 1))
        p.drawRoundedRect(box, 18, 18)

    def places(self):
        return []

    def what(self, at):
        return next((name for name, box in self.places() if box.contains(at)), None)

    def mouseMoveEvent(self, e):
        over = self.what(e.position())
        if over != self.over:
            self.over = over
            self.setCursor(Qt.PointingHandCursor if over else Qt.ArrowCursor)
            self.update()
            if tip := TIPS.get(over):
                QToolTip.showText(e.globalPosition().toPoint(), tip, self)

    def leaveEvent(self, _):
        self.over = None
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and (name := self.what(e.position())):
            self.press(name)
        e.accept()

    def mousePressEvent(self, e):
        e.accept()

    def wheelEvent(self, e):
        e.ignore()


class Tools(Plate):
    """The bar on the right."""

    WIDE = 66

    def __init__(self, stage):
        super().__init__(stage)
        self.styles = Styles(stage)
        self.styles.hide()
        self.setFixedSize(self.WIDE, int(self.rows()[1]))

    def rows(self):
        """[(name, box)], how tall."""
        out, y, w = [], 14.0, self.WIDE

        def row(names, high, size):
            nonlocal y
            step = (w - 14) / len(names)
            for i, name in enumerate(names):
                out.append((name, QRectF(7 + step * i + (step - size) / 2, y + (high - size) / 2, size, size)))
            y += high

        row(["leave"], 38, 34)
        y += 8
        for name in ("pen", "marker", "eraser"):
            row([name], 40, 38)
        y += 8
        for i in range(0, len(INKS), 2):
            row([f"ink:{INKS[i]}", f"ink:{INKS[i + 1]}"], 25, 23)
        row(["size"], 34, 34)
        y += 8
        row(["undo"], 36, 34)
        row(["clear"], 36, 34)
        y += 8
        row(["back", "next"], 28, 25)
        row(["count"], 18, 40)
        row(["new"], 32, 30)
        y += 8
        row(["style"], 36, 34)
        row(["save"], 36, 34)
        return out, y + 16

    def places(self):
        return self.rows()[0]

    def settle(self):
        """Where it lies: right, in the middle, small enough for the screen."""
        self.move(self.stage.width() - self.width() - 12, max(6, (self.stage.height() - self.height()) // 2))

    def press(self, name):
        stage = self.stage
        if name != "style":
            self.styles.hide()
        if name in ("pen", "marker", "eraser"):
            stage.tool = name
        elif name.startswith("ink:"):
            stage.ink = name[4:]
            if stage.tool == "eraser":
                stage.tool = "pen"
        elif name == "size":
            stage.thick = SIZES[(SIZES.index(stage.thick) + 1) % len(SIZES)]
        elif name == "undo":
            stage.undo()
        elif name == "clear":
            stage.clear_by_hand()
        elif name == "back":
            stage.go_page(stage.page - 1)
        elif name == "next":
            stage.go_page(stage.page + 1)
        elif name == "new":
            stage.new_page()
        elif name == "style":
            self.styles.toggle(self)
        elif name == "save":
            stage.on_save()
        elif name == "leave":
            stage.leave()
        stage.cursor_for(None)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.paint_plate(p)
        stage, (_, _, ink, quiet, chosen) = self.stage, self.shades()
        if stage.world is None:
            return
        rows = dict(self.places())
        p.setPen(QPen(faded(quiet, 0.35), 1))
        for after in ("leave", "eraser", "size", "clear", "new"):
            y = rows[after].bottom() + 7
            p.drawLine(QPointF(17, y), QPointF(self.WIDE - 17, y))
        for name, box in rows.items():
            free = not (name == "back" and stage.page == 0 or name == "next" and stage.page >= len(stage.pages) - 1 or name == "new" and stage.desk)
            if name == stage.tool or (name == self.over and free and not name.startswith("ink:") and name != "count"):
                p.setPen(Qt.NoPen)
                p.setBrush(chosen if name == stage.tool else faded(chosen, chosen.alphaF() * 0.6))
                p.drawRoundedRect(box, 10, 10)
            if name.startswith("ink:"):
                colour, mine = stage.ink_of(name[4:]), name[4:] == stage.ink
                p.setPen(QPen(faded(quiet, 0.45), 1))
                p.setBrush(colour)
                p.drawEllipse(box.center(), 8.0 + (name == self.over), 8.0 + (name == self.over))
                if mine:
                    p.setPen(QPen(ink, 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(box.center(), 11.2, 11.2)
            elif name == "size":
                p.setPen(QPen(stage.ink_of(stage.ink), 4.6 * stage.thick, Qt.SolidLine, Qt.RoundCap))
                wave = QPainterPath(QPointF(box.left() + 6, box.center().y() + 3))
                wave.cubicTo(box.center() + QPointF(-5, -10), box.center() + QPointF(5, 10), QPointF(box.right() - 6, box.center().y() - 3))
                p.setBrush(Qt.NoBrush)
                p.drawPath(wave)
            elif name == "count":
                p.setPen(quiet)
                font = QFont("Segoe UI Variable Text")
                font.setPixelSize(12)
                p.setFont(font)
                p.drawText(box, Qt.AlignCenter, f"{stage.page + 1} / {len(stage.pages)}")
            else:
                icon(p, name, box.adjusted(7, 7, -7, -7) if box.width() > 28 else box.adjusted(3, 3, -3, -3),
                     stage.ink_of(stage.ink) if name in ("pen", "marker") and name == stage.tool and stage.ink != "main" else ink if free else faded(ink, 0.25))


class Styles(Plate):
    """How the board looks: which board, what is on the paper, how big she writes."""

    BOARDS = (("whiteboard", "White"), ("night", "Black"), ("own", "My colour"), ("blackboard", "Chalkboard"), ("notebook", "Notebook"), ("space", "Night sky"))
    PAPER = (("plain", "Plain"), ("dots", "Dots"), ("grid", "Grid"), ("lines", "Lines"))
    WRITING = (("small", "Small"), ("normal", "Normal"), ("large", "Large"))

    def __init__(self, stage):
        super().__init__(stage)
        self.setFixedSize(376, 404)

    def toggle(self, bar):
        if self.isVisible():
            self.hide()
            return
        self.move(bar.x() - self.width() - 6, max(6, min(self.stage.height() - self.height() - 6, bar.y() + bar.height() - self.height())))
        self.show()
        self.raise_()

    def groups(self):
        return (("Board", 44, self.BOARDS, 108, 62, 3), ("Paper", 250, self.PAPER, 79, 40, 4), ("New writing", 332, self.WRITING, 108, 36, 3))

    def places(self):
        out = []
        for _, top, items, w, h, across in self.groups():
            for i, (name, _) in enumerate(items):
                out.append((name, QRectF(22 + (i % across) * (w + 7), top + (i // across) * (h + 22), w, h)))
        return out

    def press(self, name):
        self.stage.on_style(name)
        self.update()

    def paintEvent(self, _):
        from penny_surfaces import DIGITAL

        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        self.paint_plate(p)
        stage, (_, rim, ink, quiet, chosen) = self.stage, self.shades()
        if stage.world is None:
            return
        head, small = QFont("Segoe UI Variable Text"), QFont("Segoe UI Variable Text")
        head.setPixelSize(14)
        head.setWeight(QFont.DemiBold)
        small.setPixelSize(12)
        rows, flat = dict(self.places()), stage.world.name in DIGITAL
        for title, top, items, *_ in self.groups():
            live = title != "Paper" or flat
            p.setFont(head)
            p.setPen(ink if live else faded(ink, 0.35))
            p.drawText(QRectF(22, top - 25, 200, 20), Qt.AlignVCenter, title)
            for name, label in items:
                box, on = rows[name], name in (stage.world.name, stage.letters) or (flat and name == stage.world.pattern)
                clip = QPainterPath()
                clip.addRoundedRect(box, 9, 9)
                p.save()
                p.setClipPath(clip)
                if title == "Board":
                    thumb = stage.thumb(name, QSize(int(box.width()), int(box.height())))
                    p.drawImage(box, thumb)
                    if name in DIGITAL:
                        DIGITAL[name].paint_pattern(p, box, stage.pattern, 11)
                elif title == "Paper":
                    world = stage.world if flat else DIGITAL["whiteboard"]
                    p.setOpacity(1 if live else 0.35)
                    p.fillRect(box, QColor(world.paper))
                    world.paint_pattern(p, box, name, 11)
                else:
                    p.fillRect(box, faded(chosen, 0.5 * chosen.alphaF()))
                p.restore()
                if title == "New writing":
                    font = QFont("Segoe Print")
                    font.setPixelSize({"small": 13, "normal": 17, "large": 22}[name])
                    p.setFont(font)
                    p.setPen(ink)
                    p.drawText(box, Qt.AlignCenter, "Abc")
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#2f6bff") if on else rim if name != self.over else quiet, 2.4 if on else 1.2))
                p.drawRoundedRect(box, 9, 9)
                if title == "Board":
                    p.setFont(small)
                    p.setPen(ink if on else quiet)
                    p.drawText(QRectF(box.left(), box.bottom() + 2, box.width(), 17), Qt.AlignCenter, label)
