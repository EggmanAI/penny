# penny_blackboard.py - the blackboard at school, with chalks and an eraser on the ledge that you can take.
import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from penny_worlds import World


def rgba(code, alpha):
    c = QColor(code)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


class Blackboard(World):
    name, dark, texture = "blackboard", True, "chalk"
    inks = {"main": "#f4f3ea", "quiet": "#b9c6bd", "red": "#ff9a94", "orange": "#ffbe85", "yellow": "#ffe48a",
            "green": "#a9e6a4", "blue": "#9fd3ff", "purple": "#d7b8ff"}
    FRAME = 26
    LEDGE = 46

    def safe_area(self, size):
        edge = self.FRAME + 34
        return QRectF(edge, edge, size.width() - 2 * edge, size.height() - 2 * edge - self.LEDGE)

    def slate(self, size):
        return QRectF(self.FRAME, self.FRAME, size.width() - 2 * self.FRAME, size.height() - 2 * self.FRAME - self.LEDGE + 12)

    def background(self, size, scale):
        image = QImage(int(size.width() * scale), int(size.height() * scale), QImage.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(scale)
        image.fill(QColor("#1f3631"))
        dice, box = random.Random(11), self.slate(size)
        p = QPainter(image)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        base = QLinearGradient(0, 0, 0, size.height())
        for at, c in ((0, "#2c4a42"), (0.45, "#27433c"), (1, "#1f3631")):
            base.setColorAt(at, QColor(c))
        p.fillRect(box, base)
        p.setClipRect(box)
        # Years of wiping: broad arcs of the sponge, each a fan of faint streaks.
        for _ in range(13):
            at = QPointF(dice.uniform(0, size.width()), dice.uniform(0, size.height()))
            long, high, turn = dice.uniform(260, 620), dice.uniform(60, 150), dice.uniform(-28, 18)
            p.save()
            p.translate(at)
            p.rotate(turn)
            for k in range(26):
                y = high * (k / 26 - 0.5)
                line = QPainterPath(QPointF(-long / 2 + dice.uniform(-30, 30), y))
                line.quadTo(QPointF(0, y - high * 0.5), QPointF(long / 2 + dice.uniform(-30, 30), y))
                p.strokePath(line, QPen(rgba("#dfeee4", dice.uniform(0.004, 0.022)), dice.uniform(3, 9), Qt.SolidLine, Qt.RoundCap))
            p.restore()
        # Clouds of old dust, then the grain of the slate.
        for cells, alpha in ((14, 0.075), (46, 0.045), (int(size.width() / 2), 0.052)):
            p.drawImage(box, self.noise(dice, cells, max(4, int(cells * size.height() / size.width())), alpha))
        light = QRadialGradient(QPointF(size.width() * 0.42, -size.height() * 0.15), size.width() * 0.85)
        for at, a in ((0, 0.20), (0.45, 0.075), (1, 0)):
            light.setColorAt(at, rgba("#fff3cf", a))
        p.fillRect(box, light)
        edge = QRadialGradient(box.center(), size.width() * 0.62)
        edge.setColorAt(0.55, QColor(0, 0, 0, 0))
        edge.setColorAt(1, QColor(0, 0, 0, 105))
        p.fillRect(box, edge)
        for i in range(16):  # the frame throws a shadow on the slate
            p.setPen(QPen(QColor(0, 0, 0, int(58 * (1 - i / 16) ** 2)), 1.4))
            p.drawLine(QPointF(box.left(), box.top() + i), QPointF(box.right(), box.top() + i))
            p.drawLine(QPointF(box.left() + i, box.top()), QPointF(box.left() + i, box.bottom()))
        p.setClipping(False)
        self.paint_frame(p, size, dice)
        self.paint_ledge(p, size, dice)
        p.end()
        return image

    @staticmethod
    def noise(dice, wide, high, alpha):
        data = bytearray(wide * high * 4)
        for i, v in enumerate(dice.randbytes(wide * high)):
            a = int(v * v / 255 * alpha)
            data[4 * i:4 * i + 4] = bytes((a * 230 // 255, a * 244 // 255, a * 232 // 255, a))
        return QImage(bytes(data), wide, high, wide * 4, QImage.Format_ARGB32_Premultiplied).copy()

    def plank(self, p, box, dice, upright):
        across = QLinearGradient(box.topLeft(), box.topRight() if upright else box.bottomLeft())
        for at, c in ((0, "#8b5e3a"), (0.18, "#a97449"), (0.6, "#8a5c38"), (1, "#5d3b22")):
            across.setColorAt(at, QColor(c))
        p.fillRect(box, across)
        p.save()
        p.setClipRect(box)
        long = box.height() if upright else box.width()
        for _ in range(int(long / 7)):  # the grain of the wood
            s, run, off = dice.uniform(-60, long), dice.uniform(50, 260), dice.uniform(1, (box.width() if upright else box.height()) - 1)
            bow = dice.uniform(-2.2, 2.2)
            a, m, b = ((off, s), (off + bow, s + run / 2), (off, s + run)) if upright else ((s, off), (s + run / 2, off + bow), (s + run, off))
            line = QPainterPath(box.topLeft() + QPointF(*a))
            line.quadTo(box.topLeft() + QPointF(*m), box.topLeft() + QPointF(*b))
            p.strokePath(line, QPen(rgba("#3a2110" if dice.random() < 0.7 else "#d9a878", dice.uniform(0.06, 0.24)), dice.uniform(0.5, 1.4)))
        p.restore()

    def paint_frame(self, p, size, dice):
        w, h, f = size.width(), size.height(), self.FRAME
        self.plank(p, QRectF(0, 0, w, f), dice, False)
        self.plank(p, QRectF(0, 0, f, h), dice, True)
        self.plank(p, QRectF(w - f, 0, f, h), dice, True)
        for x in (f, w - f):  # mitred corners
            p.setPen(QPen(QColor(35, 18, 6, 130), 1.2))
            p.drawLine(QPointF(0 if x == f else w, 0), QPointF(x, f))
        inner = self.slate(size)
        p.setPen(QPen(QColor(30, 16, 6, 190), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(inner.adjusted(-1, -1, 1, 8))

    def paint_ledge(self, p, size, dice):
        top = size.height() - self.LEDGE
        for i in range(14):
            p.fillRect(QRectF(self.FRAME, top - 14 + i, size.width() - 2 * self.FRAME, 1), QColor(0, 0, 0, 5 * i))
        self.plank(p, QRectF(0, top, size.width(), self.LEDGE), dice, False)
        p.fillRect(QRectF(0, top, size.width(), 2), rgba("#e3b98c", 0.55))
        p.fillRect(QRectF(0, top + 15, size.width(), 2.5), QColor(30, 15, 5, 110))
        for _ in range(240):  # fallen dust
            x = size.width() * 0.5 + dice.gauss(0, size.width() * 0.22)
            p.setPen(Qt.NoPen)
            p.setBrush(rgba("#fdfbf2", dice.uniform(0.04, 0.28)))
            p.drawEllipse(QPointF(x, top + dice.uniform(3, 14)), dice.uniform(0.6, 2.6), dice.uniform(0.4, 1.1))
        for name, place in self.tools(size):  # the chalks
            if name == "eraser":
                continue
            x, long = place.x(), place.width()
            p.save()
            p.translate(x, top + 7 + dice.uniform(-1, 1))
            p.rotate(dice.uniform(-5, 5))
            body = QLinearGradient(0, -5, 0, 5)
            body.setColorAt(0, QColor(self.inks[name]).lighter(106))
            body.setColorAt(1, QColor(self.inks[name]).darker(150))
            p.setBrush(QColor(0, 0, 0, 60))
            p.drawRoundedRect(QRectF(1, -2, long, 10), 4, 4)
            p.setBrush(body)
            p.drawRoundedRect(QRectF(0, -5, long, 10), 3.5, 3.5)
            p.restore()
        x = self.tools(size)[-1][1].x()  # the eraser
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawRoundedRect(QRectF(x + 2, top - 11, 104, 24), 4, 4)
        p.setBrush(QColor("#ded8c8"))
        p.drawRoundedRect(QRectF(x, top - 1, 102, 11), 3, 3)
        wood = QLinearGradient(0, top - 15, 0, top + 1)
        wood.setColorAt(0, QColor("#d9a064"))
        wood.setColorAt(1, QColor("#a06a38"))
        p.setBrush(wood)
        p.drawRoundedRect(QRectF(x, top - 15, 102, 16), 4, 4)

    def tools(self, size):
        """(what it is, where it lies)"""
        top, x, out = size.height() - self.LEDGE, size.width() * 0.10, []
        for name, long in (("main", 50), ("yellow", 46), ("blue", 52), ("red", 40), ("green", 48)):
            out.append((name, QRectF(x, top, long, 14)))
            x += long + 24
        return out + [("eraser", QRectF(size.width() * 0.84, top - 15, 102, 26))]

    def tool_at(self, size, at):
        return next((name for name, box in self.tools(size) if box.adjusted(-8, -10, 8, 14).contains(at)), None)

    # chalk dust in the light
    @staticmethod
    def motes(size, t):
        for i in range(26):
            a, b, c = math.sin(i * 12.9898) * 43758.5453 % 1, math.sin(i * 78.233) * 12543.123 % 1, math.sin(i * 39.425) * 7531.77 % 1
            x = (a * size.width() + t * (4 + 7 * b) + 22 * math.sin(t * 0.31 + i)) % size.width()
            y = (b * size.height() + t * (3 + 6 * c) + 14 * math.sin(t * 0.23 + 2 * i)) % (size.height() - 90)
            yield QPointF(x, y), 0.9 + 1.5 * c, 0.07 + 0.16 * a * (0.6 + 0.4 * math.sin(t * 0.8 + i * 1.7))

    def paint_live(self, p, size, t):
        p.setPen(Qt.NoPen)
        for at, r, alpha in self.motes(size, t):
            p.setBrush(rgba("#fff8e0", alpha))
            p.drawEllipse(at, r, r)

    def live_areas(self, size, t):
        return [QRectF(at.x() - r - 2, at.y() - r - 2, 2 * r + 4, 2 * r + 4) for at, r, _ in self.motes(size, t)]

    def paint_entrance(self, p, size, picture, t):
        """It slides down like the heavy boards at school, and settles with a small bounce."""
        if t <= 0:
            return
        drop = 1 - (1 - min(1.0, t / 0.72)) ** 3 if t < 0.72 else 1 - 0.022 * math.sin((t - 0.72) / 0.28 * math.pi) * (1 - t) / 0.28
        y = -size.height() * (1 - drop)
        p.fillRect(QRectF(0, 0, size.width(), size.height()), QColor(8, 12, 12, int(170 * min(1.0, t * 2.2))))
        p.drawImage(QPointF(0, y), picture)
        for i in range(0, 34, 2):
            p.fillRect(QRectF(0, size.height() + y + i, size.width(), 2), QColor(0, 0, 0, int(90 * (1 - i / 34) ** 2)))
