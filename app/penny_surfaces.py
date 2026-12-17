# penny_surfaces.py - the digital boards: a clean whiteboard and a dark one, plain or with dots, a grid or lines.
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from penny_motion import ease_out
from penny_worlds import World

PATTERNS = ("plain", "dots", "grid", "lines")
STEP = 32  # between two dots or lines


class Digital(World):
    """Flat, bright and sharp: nothing moves on it and nothing is in the way."""

    texture = "marker"
    open_s = 0.5

    def __init__(self, name, title, dark, paper, rule, inks):
        self.name, self.title, self.dark, self.paper, self.rule, self.inks = name, title, dark, paper, rule, inks
        self.pattern = "plain"

    def safe_area(self, size):
        return QRectF(48, 44, size.width() - 96, size.height() - 92)

    def background(self, size, scale):
        image = QImage(int(size.width() * scale), int(size.height() * scale), QImage.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(scale)
        image.fill(QColor(self.paper))
        p = QPainter(image)
        self.paint_pattern(p, QRectF(0, 0, size.width(), size.height()), self.pattern)
        p.end()
        return image

    def paint_pattern(self, p, box, pattern, step=STEP):
        rule = QColor(self.rule)
        xs = [box.left() + step * i for i in range(1, int(box.width() / step) + 1)]
        ys = [box.top() + step * i for i in range(1, int(box.height() / step) + 1)]
        p.setRenderHint(QPainter.Antialiasing, pattern == "dots")
        if pattern == "dots":
            p.setPen(Qt.NoPen)
            p.setBrush(rule)
            for y in ys:
                for x in xs:
                    p.drawEllipse(QPointF(x, y), 1.35, 1.35)
        elif pattern in ("grid", "lines"):
            faint = QColor(rule)
            faint.setAlphaF(0.55)
            p.setPen(QPen(faint, 1))
            for y in ys:
                p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
            for x in xs if pattern == "grid" else ():
                p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))

    def paint_live(self, p, size, t):
        pass

    def live_areas(self, size, t):
        return []

    def paint_entrance(self, p, size, picture, t):
        """It comes up like a sheet that is pulled over the screen."""
        if t <= 0:
            return
        up = ease_out(min(1.0, t))
        p.fillRect(QRectF(0, 0, size.width(), size.height()), QColor(10, 12, 18, int(120 * up)))
        p.drawImage(QPointF(0, size.height() * (1 - up)), picture)


DIGITAL = {
    "whiteboard": Digital("whiteboard", "Whiteboard", False, "#fcfcfa", "#cfd3dc", {
        "main": "#1c2030", "quiet": "#7d8496", "red": "#dc3545", "orange": "#e06c10", "yellow": "#b98500", "green": "#16924c",
        "blue": "#2360e8", "purple": "#8438d6", "pink": "#db2f84"}),
    "night": Digital("night", "Black board", True, "#0b0b0d", "#2e2f36", {
        "main": "#f1f2f6", "quiet": "#8f96a8", "red": "#ff7b7b", "orange": "#ffa860", "yellow": "#ffd75e", "green": "#6fe09a",
        "blue": "#7cb4ff", "purple": "#c79bff", "pink": "#ff8fc4"}),
}
DEFAULT_COLOUR = "#14324a"
DIGITAL["own"] = Digital("own", "Board", True, DEFAULT_COLOUR, "#3a5568", DIGITAL["night"].inks)


def tint(colour):
    """Your own colour of board. The inks follow: light ones on a dark board, dark ones on a light board."""
    paper, own = QColor(colour), DIGITAL["own"]
    if not paper.isValid():
        paper = QColor(DEFAULT_COLOUR)

    def linear(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    light = 0.2126 * linear(paper.redF()) + 0.7152 * linear(paper.greenF()) + 0.0722 * linear(paper.blueF())
    own.paper, own.dark = paper.name(), light < 0.22
    own.inks = DIGITAL["night" if own.dark else "whiteboard"].inks
    to, share = QColor("#ffffff" if own.dark else "#1c2030"), 0.24 if own.dark else 0.2
    own.rule = QColor.fromRgbF(*(a * (1 - share) + b * share for a, b in zip(paper.getRgbF()[:3], to.getRgbF()[:3]))).name()
