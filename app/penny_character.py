# penny_character.py - Penny, the minimal pencil: clean shapes, friendly colours, no face, and the line she writes while somebody talks.
import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QPolygonF

from penny_motion import CREAM, faded

SUN, SUN_LIGHT, SUN_DEEP = QColor("#ffc738"), QColor("#ffe388"), QColor("#e59618")
ERASER, ERASER_DEEP, METAL, METAL_DARK = QColor("#ff90a4"), QColor("#e46d84"), QColor("#e3e7ee"), QColor("#a3acb9")
WOOD, WOOD_DEEP, LEAD = QColor("#fae0bc"), QColor("#e7be89"), QColor("#32343d")
HERS, YOURS = QColor("#f7a912"), QColor("#3d8bff")  # the line for her voice, and for yours


def shape_of(length, wide):
    """Minimal, friendly pencil parts standing on the tip at (0, 0): (lead, wood, body, metal, eraser, whole)."""
    half, wood = wide / 2, wide * 1.15
    lead = QPainterPath(QPointF(0, 0))
    lead.lineTo(-half * 0.38, -wood * 0.38)
    lead.lineTo(half * 0.38, -wood * 0.38)
    lead.closeSubpath()

    cone = QPainterPath(QPointF(0, 0))
    cone.lineTo(-half, -wood)
    # Two clean gentle scallops where paint meets sharpened wood.
    cone.quadTo(QPointF(-half * 0.5, -wood - wide * 0.16), QPointF(0, -wood))
    cone.quadTo(QPointF(half * 0.5, -wood - wide * 0.16), QPointF(half, -wood))
    cone.closeSubpath()

    top = -length
    eraser_h, metal_h = wide * 0.64, wide * 0.40
    body_top = top + eraser_h + metal_h
    body = QPainterPath()
    body.addRect(QRectF(-half, body_top, wide, max(2.0, length - wood - eraser_h - metal_h + wide * 0.03)))

    metal = QPainterPath()
    metal.addRect(QRectF(-half * 1.03, top + eraser_h, wide * 1.03, metal_h))

    eraser = QPainterPath()
    eraser.addRoundedRect(QRectF(-half * 0.96, top, wide * 0.96, eraser_h + wide * 0.28), wide * 0.38, wide * 0.38)

    whole = QPainterPath()
    whole.setFillRule(Qt.WindingFill)
    for part in (cone, body, metal, eraser):
        whole.addPath(part)
    return lead, cone, body, metal, eraser, whole.simplified()


_shapes = {}


def paint_penny(
    p,
    length=60.0,
    wide=18.0,
    eyes=1.0,
    gaze=(0.0, 0.0),
    smile=0.3,
    mouth=0.0,
    ink=None,
    body_colors=None,
):
    """Minimal, child-friendly pencil standing on its tip at the painter's origin (no face)."""
    del eyes, gaze, smile, mouth  # kept in signature for backwards compatibility
    key = (round(length, 1), round(wide, 1))
    if key not in _shapes:
        _shapes[key] = shape_of(*key)
    lead, cone, body, metal, eraser, whole = _shapes[key]
    half = wide / 2

    # Soft shadow and crisp cream sticker rim so it reads cleanly on dark and light screens.
    for w, alpha in ((0.56, 12), (0.36, 20), (0.24, 30)):
        p.strokePath(
            whole.translated(wide * 0.06, wide * 0.10),
            QPen(QColor(32, 22, 6, alpha), wide * w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin),
        )
    p.strokePath(whole, QPen(CREAM, wide * 0.20, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    p.fillPath(eraser, side(half, ERASER.lighter(108), ERASER, ERASER_DEEP))
    p.fillPath(metal, side(half, QColor("#ffffff"), METAL, METAL_DARK))
    top = metal.boundingRect()
    p.setPen(QPen(faded(METAL_DARK, 0.85), max(0.6, wide * 0.05)))
    for k in (0.35, 0.68):
        p.drawLine(QPointF(top.left(), top.top() + top.height() * k), QPointF(top.right(), top.top() + top.height() * k))

    b_light, b_mid, b_dark = body_colors or (SUN_LIGHT, SUN, SUN_DEEP)
    p.fillPath(body, side(half, b_light, b_mid, b_dark))
    # Two clean subtle pencil facets.
    p.setPen(QPen(faded(b_dark, 0.34), max(0.5, wide * 0.045)))
    box = body.boundingRect()
    for x in (-half * 0.34, half * 0.34):
        p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))

    p.fillPath(cone, side(half, WOOD, WOOD, WOOD_DEEP))
    p.fillPath(lead, ink or LEAD)


def side(half, light, middle, dark):
    """Round like a pencil: soft light from the left."""
    g = QLinearGradient(-half, 0, half, 0)
    for at, c in ((0, middle), (0.24, light), (0.58, middle), (1, dark)):
        g.setColorAt(at, c)
    return g


# ------------------------------------------------------- what she turns into (minimal, no face)
def edge_and_shadow(p, whole, wide):
    for w, alpha in ((0.56, 12), (0.36, 20), (0.24, 30)):
        p.strokePath(
            whole.translated(wide * 0.06, wide * 0.10),
            QPen(QColor(32, 22, 6, alpha), wide * w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin),
        )
    p.strokePath(whole, QPen(CREAM, wide * 0.18, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))


def paint_chalk(p, colour, eyes=1.0, gaze=(0, 0), worn=0.0):
    """A clean stick of chalk, worn slanted at the tip. No face."""
    del eyes, gaze
    wide, long = 15.0, 46.0 - 7 * worn
    half = wide / 2
    stick = QPainterPath(QPointF(-half * 0.25, 0))
    stick.lineTo(half * 0.55, -1.2)
    stick.quadTo(QPointF(half, -2.4), QPointF(half, -7))
    stick.lineTo(half, -long + 3)
    stick.quadTo(QPointF(half, -long), QPointF(half - 3, -long))
    stick.lineTo(-half + 3, -long)
    stick.quadTo(QPointF(-half, -long), QPointF(-half, -long + 3))
    stick.lineTo(-half, -5)
    stick.quadTo(QPointF(-half, -1), QPointF(-half * 0.25, 0))
    stick.closeSubpath()
    edge_and_shadow(p, stick, wide)
    p.fillPath(stick, side(half, colour.lighter(112), colour, colour.darker(126)))
    p.setPen(QPen(faded(QColor("#ffffff"), 0.45), 1.1, Qt.SolidLine, Qt.RoundCap))
    for x, y, run in ((-3.2, -13, 6), (2.4, -36, 5)):
        p.drawLine(QPointF(x, y), QPointF(x + 0.3, y - run))


def paint_highlighter(p, colour, eyes=1.0, gaze=(0, 0)):
    """A clean chisel-tip highlighter. No face."""
    del eyes, gaze
    wide, half = 18.0, 9.0
    felt = QPolygonF([QPointF(-5.2, -0.5), QPointF(5.2, -5.2), QPointF(5.2, -13), QPointF(-5.2, -13)])
    tip, neck, body = QPainterPath(), QPainterPath(), QPainterPath()
    tip.addPolygon(felt)
    tip.closeSubpath()
    neck.addPolygon(QPolygonF([QPointF(-6.2, -12), QPointF(6.2, -12), QPointF(half, -20), QPointF(-half, -20)]))
    neck.closeSubpath()
    body.addRoundedRect(QRectF(-half, -54, wide, 35), 4.0, 4.0)
    whole = QPainterPath()
    whole.setFillRule(Qt.WindingFill)
    for part in (tip, neck, body):
        whole.addPath(part)
    edge_and_shadow(p, whole.simplified(), wide * 0.85)
    p.fillPath(tip, side(half * 0.6, colour.lighter(118), colour, colour.darker(118)))
    p.fillPath(neck, side(half, QColor("#4b4f5e"), QColor("#343744"), QColor("#23252f")))
    p.fillPath(body, side(half, colour.lighter(124), colour, colour.darker(120)))
    p.fillRect(QRectF(-half, -50, wide, 3.8), faded(QColor("#ffffff"), 0.55))


def paint_eraser(p, eyes=1.0, gaze=(0, 0), press=0.0):
    """A clean wood-and-felt blackboard eraser. No face."""
    del eyes, gaze
    felt, wood = QPainterPath(), QPainterPath()
    felt.addRoundedRect(QRectF(-30, -11 + press, 60, 12 - press), 3, 3)
    wood.addRoundedRect(QRectF(-30, -30 + press, 60, 20), 5, 5)
    whole = felt.united(wood)
    edge_and_shadow(p, whole, 16)
    p.fillPath(felt, QColor("#d7d2c4"))
    p.setPen(QPen(QColor(120, 112, 96, 120), 1))
    for x in range(-24, 28, 6):
        p.drawLine(QPointF(x, -9 + press), QPointF(x, -1))
    g = QLinearGradient(0, -30, 0, -10)
    g.setColorAt(0, QColor("#f0bd80"))
    g.setColorAt(1, QColor("#bf8246"))
    p.fillPath(wood, g)


class Dust:
    """What falls off the chalk: a few grains that drop, slow down and are gone."""

    def __init__(self):
        self.grains = []  # [x, y, vx, vy, age, life, size, colour]

    def puff(self, at, colour, count=1, wide=3.0, push=26.0):
        for _ in range(count):
            if len(self.grains) < 90:
                self.grains.append([at.x() + random.uniform(-wide, wide), at.y() + random.uniform(-2, 2),
                                    random.gauss(0, push), random.uniform(-push, push * 0.4), 0.0,
                                    random.uniform(0.35, 0.95), random.uniform(0.6, 1.9), colour])

    def step(self, dt):
        for g in self.grains:
            g[4] += dt
            g[2] *= 1 - 2.2 * dt
            g[3] += 210 * dt
            g[0] += g[2] * dt
            g[1] += g[3] * dt
        self.grains = [g for g in self.grains if g[4] < g[5]]

    def bounds(self):
        if not self.grains:
            return QRectF()
        xs, ys = [g[0] for g in self.grains], [g[1] for g in self.grains]
        return QRectF(min(xs) - 4, min(ys) - 4, max(xs) - min(xs) + 8, max(ys) - min(ys) + 8)

    def paint(self, p):
        p.setPen(Qt.NoPen)
        for x, y, _, _, age, life, size, colour in self.grains:
            p.setBrush(faded(colour, 0.75 * (1 - age / life)))
            p.drawEllipse(QPointF(x, y), size, size)


class Penny:
    """Her at the bottom of the screen, and the line she writes: the voice itself, as it is spoken."""

    REACH = 96.0  # how long the line is before it fades
    PACE = 118.0  # pixels a second

    def __init__(self, yours=None, hers=None, body_colors=None):
        self.size = self.grow = 0.0  # 0..1, how far she has come up
        self.heat = 0.0  # loudness, smoothed
        self.t = self.wave = self.shiver = 0.0
        self.line = []  # (how long ago, height, sideways), newest first
        self.lean = 0.0
        self.colour = [1.0]  # 1 = her voice, 0 = yours
        self.away = 0.0  # 1 = she has flown off to draw
        self.mode = "listening"
        self.yours_color = QColor(yours) if yours else YOURS
        self.hers_color = QColor(hers) if hers else HERS
        self.body_colors = body_colors

    def closed(self):
        return self.size < 0.004 and abs(self.grow) < 0.05

    def step(self, dt, mode, bands, level, there, away=False):
        self.mode, self.t = mode, self.t + dt
        stiff, damp = (210, 17) if there else (260, 34)  # she hops up, and leaves without fuss
        self.grow += ((1.0 if there else 0.0) - self.size) * stiff * dt - self.grow * damp * dt
        self.size = max(0.0, self.size + self.grow * dt)
        self.heat += (level - self.heat) * (1 - math.exp(-dt * (30 if level > self.heat else 8)))
        self.away += ((1.0 if away else 0.0) - self.away) * (1 - math.exp(-dt * 14))
        self.colour[0] += ((0.0 if mode == "listening" else 1.0) - self.colour[0]) * (1 - math.exp(-dt * 9))
        self.write(dt, mode, bands)
        tilt = {"listening": 10.0 + 5 * self.heat, "asking": 15.0, "working": 15.0 + 5 * math.sin(self.t * 2.2)}.get(
            mode, 12.0 + 7.0 * self.heat * math.sin(self.wave * 0.5))
        self.lean += (tilt - self.lean) * (1 - math.exp(-dt * 10))

    def write(self, dt, mode, bands):
        """Where the tip is now; what it wrote before moves away to the left."""
        high = sum(bands[6:]) / 6 if bands else 0.0
        side = 0.0
        if mode == "working":  # thinking: she doodles loops
            self.wave += dt * 27
            y, side = 7.0 * math.sin(self.wave), 8.5 * math.cos(self.wave)
        else:
            self.wave += dt * math.tau * (4.6 + 3.2 * high)
            self.shiver += dt * math.tau * (11 + 6 * high)
            y = 15.0 * self.heat * (0.74 * math.sin(self.wave) + 0.36 * math.sin(self.shiver))
            y += 0.9 * math.sin(self.t * 2.0)
        self.line = [(x + self.PACE * dt, h, s) for x, h, s in self.line if x < self.REACH]
        self.line.insert(0, (0.0, y, side))

    def tip(self):
        _, y, side = self.line[0] if self.line else (0, 0.0, 0.0)
        return QPointF(side, y)

    def paint(self, p, at):
        """`at`: where her tip rests."""
        if self.size <= 0.004 or len(self.line) < 2:
            return
        show = min(1.0, self.size)
        self.paint_line(p, at, show)
        if self.away < 0.98:
            p.save()
            p.setOpacity(p.opacity() * (1 - self.away) * min(1.0, show * 1.6))
            p.translate(at + self.tip() + QPointF(0, 34 * (1 - show) - 26 * self.away))
            p.rotate(self.lean + 34 * (1 - self.size))
            p.scale(0.55 + 0.45 * self.size, (0.55 + 0.45 * self.size) * (1 + 0.05 * self.heat))
            paint_penny(p, 56, 17, body_colors=self.body_colors)
            p.restore()

    def paint_line(self, p, at, show):
        points = [at + QPointF(-x + s, y) for x, y, s in self.line]
        k = self.colour[0]
        ink = QColor.fromRgbF(*(self.yours_color.getRgbF()[i] * (1 - k) + self.hers_color.getRgbF()[i] * k for i in range(3)))
        line = QPolygonF(points)
        for colour, wide, low in ((QColor(30, 22, 6, 46), 5.2, 1.1), (ink, 3.0, 0.0)):
            fade = QLinearGradient(at.x(), 0, at.x() - self.REACH * show, 0)
            fade.setColorAt(0, faded(colour, show))
            fade.setColorAt(0.55, faded(colour, 0.85 * show))
            fade.setColorAt(1, faded(colour, 0))
            p.setPen(QPen(fade, wide, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPolyline(line.translated(0, low))
