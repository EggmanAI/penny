# penny_ink.py - how ink looks and how a pen puts it down: plain on your desktop, chalk on a blackboard.
import bisect
import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QTransform)

from penny_motion import CREAM, ease, faded
from penny_svg import join_style

RIM = 3.4  # the light edge around a drawing that stands on the desktop by itself


class Look:
    """The ink of a place. `grain` breaks it up like chalk; `shade` is how strongly shapes are filled."""

    def __init__(self, inks=None, dark=True, family="Segoe UI", grain=0.0, shade=1.0, outline=False, glow=0.0,
                 tool="pencil", bold=False, letters=1.0):
        self.inks, self.dark, self.family = inks or {}, dark, family
        self.grain, self.shade, self.outline, self.glow = grain, shade, outline, glow
        self.tool, self.bold = tool, bold  # what she writes with here
        self.letters = letters  # how big she writes: 1 is normal

    def fit(self, colour):
        """The same colour, unless it could not be read here."""
        if colour is None or not self.inks:
            return colour
        light = (0.30 * colour.redF() + 0.59 * colour.greenF() + 0.11 * colour.blueF())
        if light > 0.40 if self.dark else light < 0.42:
            return colour
        if colour.hslSaturationF() < 0.22:
            return faded(QColor(self.inks["main"]), colour.alphaF())
        nearest = min((QColor(self.inks[n]) for n in ("red", "orange", "yellow", "green", "blue", "purple") if n in self.inks),
                      key=lambda ink: abs((ink.hslHueF() - colour.hslHueF() + 0.5) % 1 - 0.5))
        return faded(nearest, colour.alphaF())

    def named(self, name, default):
        """The ink a drawing asks for by name ("red"), in the tone of this place."""
        return QColor(self.inks[name]) if name in self.inks else default


PLAIN = Look()


# ----------------------------------------------------------------- grain
_grains = {}


def grain_tile(strength):
    """Where chalk catches on the board and where it skips. Seen only through DestinationIn."""
    key = round(strength, 2)
    if key not in _grains:
        dice, size = random.Random(7), 320
        tile = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
        tile.fill(QColor(0, 0, 0, 255))
        p = QPainter(tile)
        p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
        for cells, deep in ((size, 0.62), (size // 2, 0.34), (size // 5, 0.16)):  # fine specks, then soft patches
            noise = QImage(cells, cells, QImage.Format_ARGB32)
            for y in range(cells):
                for x in range(cells):
                    v = dice.random()
                    noise.setPixelColor(x, y, QColor(0, 0, 0, int(255 * key * deep * v ** 1.7)))
            p.setRenderHint(QPainter.SmoothPixmapTransform, cells < size)
            p.drawImage(QRectF(0, 0, size, size), noise)
        p.end()
        _grains[key] = QBrush(tile)
    return _grains[key]


def through_grain(p, box, look, paint):
    """Runs paint(painter) for this box, broken up like chalk when the place asks for it."""
    if not look.grain:
        paint(p)
        return
    k = p.device().devicePixelRatioF()
    box = QRectF(box.toAlignedRect())
    piece = QImage(max(1, int(box.width() * k)), max(1, int(box.height() * k)), QImage.Format_ARGB32_Premultiplied)
    piece.setDevicePixelRatio(k)
    piece.fill(0)
    q = QPainter(piece)
    q.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    q.translate(-box.topLeft())
    paint(q)
    q.setOpacity(1.0)
    q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
    q.fillRect(box, grain_tile(look.grain))  # the grain belongs to the board: it stays put while the line grows
    q.end()
    p.drawImage(box.topLeft(), piece)


# ---------------------------------------------------------------- tracks
class Track:
    """One unbroken line for the pen to follow."""

    def __init__(self, points):
        self.points, self.at = points, [0.0]
        for a, b in zip(points, points[1:]):
            self.at.append(self.at[-1] + math.hypot(b.x() - a.x(), b.y() - a.y()))
        self.long = self.at[-1]

    def tip(self, far):
        if far >= self.long:
            return self.points[-1]
        i = max(1, bisect.bisect_right(self.at, max(0.0, far)))
        a, b, step = self.points[i - 1], self.points[i], self.at[i] - self.at[i - 1]
        return a + (b - a) * ((far - self.at[i - 1]) / step if step else 0)

    def upto(self, far):
        i = bisect.bisect_right(self.at, far)
        return self.points[:i] + ([self.tip(far)] if far < self.long else [])


def tracks_of(path):
    """Curves become fine polylines, about a quarter of a pixel true."""
    fine = QTransform().scale(4, 4)
    out = []
    for polygon in path.toSubpathPolygons(fine):
        points = [QPointF(q.x() / 4, q.y() / 4) for q in polygon]
        if len(points) > 1:
            out.append(Track(points))
    return out


class Sketch:
    """A shape on its way onto the paper: the pen goes round its outline, the filling washes in behind it."""

    def __init__(self, shape, look):
        self.shape, self.look = shape, look
        self.fill, self.stroke, self.width = shape.fill, shape.stroke, shape.width
        if look.inks:
            flat = look.fit(shape.flat())
            self.stroke = look.fit(self.stroke)
            if flat is not None and not shape.words:
                if self.stroke is None and look.outline:
                    self.stroke, self.width = QColor(flat), 2.6
                self.fill = faded(flat, look.shade)
            elif shape.words:
                self.fill = flat
            self.width = max(self.width, 2.4) if self.stroke else 0.0
        self.box = shape.path.boundingRect()
        edge = self.width / 2 + RIM + 3 + look.glow
        self.bounds = self.box.adjusted(-edge, -edge, edge, edge)
        self.tracks = tracks_of(shape.path) if self.stroke is not None and not shape.words else []
        self.long = sum(t.long for t in self.tracks)
        if shape.words:
            self.draw_s = min(1.10, 0.14 + len(shape.words) / 24)
        elif self.tracks:
            self.draw_s = min(1.25, max(0.16, 0.12 + self.long / 950))
        else:
            self.draw_s = min(0.65, 0.16 + math.hypot(self.box.width(), self.box.height()) / 900)

    def ink_colour(self):
        colour = self.stroke or self.fill
        return QColor(colour.rgb()) if isinstance(colour, QColor) else None

    def start(self):
        if self.tracks:
            return self.tracks[0].points[0]
        return QPointF(self.box.left(), self.box.center().y())

    def pen(self, t):
        """Where the pen is at t (0..1)."""
        if self.tracks:
            far = ease(t / 0.85) * self.long
            for track in self.tracks:
                if far <= track.long:
                    return track.tip(far)
                far -= track.long
            return self.tracks[-1].points[-1]
        along = ease(t)
        wave = 0.0 if self.shape.words else math.sin(along * math.tau * 1.5) * 0.28
        return QPointF(self.box.left() + self.box.width() * along, self.box.center().y() + self.box.height() * wave)

    # painting
    def wash(self, colour, t):
        """The filling, as far as it has come."""
        if t >= 1:
            return QBrush(colour)
        if not isinstance(colour, QColor):
            return None
        soft = 22 + self.box.width() * 0.35
        front = self.box.left() + (self.box.width() + soft) * t
        flow = QLinearGradient(front - soft, 0, front, 0)
        flow.setColorAt(0, colour)
        flow.setColorAt(1, faded(colour, 0))
        return QBrush(flow)

    def paint(self, p, t=1.0):
        if self.look.glow and t > 0:
            self.paint_glow(p, t)
        through_grain(p, self.bounds, self.look, lambda q: self.paint_ink(q, t))

    def paint_glow(self, p, t):
        colour = self.stroke or (self.fill if isinstance(self.fill, QColor) else None)
        if colour is None or self.shape.words:
            return
        for wide, alpha in ((self.look.glow, 0.10), (self.look.glow / 2, 0.16)):
            self.trace(p, QPen(faded(colour, alpha), self.width + wide, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin), t)

    def paint_ink(self, p, t):
        shape = self.shape
        if shape.words:
            self.paint_words(p, self.fill or QColor("#ffffff"), t)
            return
        if self.fill is not None:
            late = 1.0 if t >= 1 else ease((t - 0.30) / 0.70) if self.tracks else ease(t)
            if late > 0:
                brush = self.wash(self.fill, late)
                if brush is None:  # a gradient just fades in
                    p.save()
                    p.setOpacity(p.opacity() * late)
                    p.fillPath(shape.path, QBrush(self.fill))
                    p.restore()
                else:
                    p.fillPath(shape.path, brush)
        if self.stroke is not None:
            pen = QPen(self.stroke, self.width, Qt.SolidLine, Qt.RoundCap, join_style(shape))
            if shape.dash:
                pen.setCapStyle(Qt.FlatCap)
                pen.setDashPattern([max(0.1, d * self.shape.grow / self.width) for d in shape.dash])
            self.trace(p, pen, t)

    def trace(self, p, pen, t):
        if t >= 1:
            p.strokePath(self.shape.path, pen)
            return
        far = ease(t / 0.85) * self.long
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for track in self.tracks:
            if far <= 0:
                break
            points = track.upto(far)
            if len(points) > 1:
                p.drawPolyline(QPolygonF(points))
            far -= track.long

    def paint_words(self, p, colour, t, edge=0.0):
        shape = self.shape
        p.save()
        p.translate(shape.at)
        p.rotate(shape.turn)
        brush = QBrush(colour)
        if t < 1:
            wide, soft = self.box.width(), 30.0
            front = (wide + soft) * ease(t)
            brush = QLinearGradient(front - soft, 0, front, 0)
            brush.setColorAt(0, colour)
            brush.setColorAt(1, faded(colour, 0))
            brush = QBrush(brush)
        path = QPainterPath()
        path.addPath(shape.maths.path) if shape.maths else path.addText(QPointF(0, 0), shape.font, shape.words)
        if edge:
            p.strokePath(path, QPen(brush, edge, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        else:
            p.fillPath(path, brush)
        p.restore()

    def paint_rim(self, p, t=1.0):
        """The light edge under a drawing without a panel, so it shows on any background."""
        # Translucent shadows and shading overlays should not cast a bright opaque sticker rim behind them.
        if self.stroke is None and isinstance(self.fill, QColor) and self.fill.alphaF() < 0.45:
            return
        if self.shape.words:
            self.paint_words(p, CREAM, t, RIM * 2)
            return
        pen = QPen(CREAM, self.width + 2 * RIM, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        if self.fill is not None:
            brush = self.wash(QColor(CREAM), 1.0 if t >= 1 else ease((t - 0.30) / 0.70) if self.tracks else ease(t))
            p.fillPath(self.shape.path, brush)
            if not self.tracks or t >= 1:
                p.strokePath(self.shape.path, QPen(brush, self.width + 2 * RIM, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if self.tracks:
            self.trace(p, pen, t)
