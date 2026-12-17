# penny_motion.py - how Penny moves: one beat per screen refresh, springs, ink that flows, soft plates.
import ctypes
import math
import threading
import time

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF

INK = QColor("#2f7df6")  # what she draws with, unless a colour is asked for: readable on white and on black
CREAM, CREAM_SOFT = QColor("#fffdf8"), QColor("#a9b0c0")
NIGHT, NIGHT_LINE = QColor("#20222b"), QColor(255, 253, 248, 30)


def faded(colour, alpha):
    """The colour with this opacity (0..1)."""
    c = QColor(colour)
    c.setAlphaF(max(0.0, min(1.0, alpha)) * c.alphaF())
    return c


# ------------------------------------------------------------------- time
class Beat(QObject):
    """Calls `tick(dt)` of everything that moves, once per refresh of the screen, whatever its speed (60 or 200 a
    second). Windows' own compositor gives the beat, so nothing is drawn twice for one picture or comes too late."""

    _beat = Signal()

    def __init__(self):
        super().__init__()
        self.moving = {}  # tick -> when it last ran
        self.waiting = False  # a beat is on its way to this thread
        self.picture = 0.0  # when the picture being made now began
        self.go = threading.Event()
        self._beat.connect(self._tick, Qt.QueuedConnection)
        threading.Thread(target=self._run, daemon=True).start()

    def start(self, tick):
        if tick not in self.moving:
            self.moving[tick] = time.perf_counter()
            self.go.set()

    def stop(self, tick):
        self.moving.pop(tick, None)
        if not self.moving:
            self.go.clear()

    def _run(self):
        flush, by_hand = ctypes.WinDLL("dwmapi").DwmFlush, 0.0
        while True:
            self.go.wait()
            before = time.perf_counter()
            if before < by_hand:
                time.sleep(0.006)
            elif flush() != 0 or not 0.0005 < time.perf_counter() - before < 0.03:
                by_hand = before + 2  # a full-screen game or a locked screen holds the beat up: keep our own a while
            if not self.waiting:
                self.waiting = True
                try:
                    self._beat.emit()
                except RuntimeError:  # the app is closing
                    return

    def _tick(self):
        self.waiting = False
        now = time.perf_counter()
        self.picture = time.monotonic()
        for tick, before in list(self.moving.items()):
            if tick in self.moving:
                self.moving[tick] = now
                tick(min(0.05, now - before))


_beat = None


def beat():
    global _beat
    _beat = _beat or Beat()
    return _beat


def clock():
    """The time, standing still while one picture is made: the pen and its ink agree to the pixel."""
    now = time.monotonic()
    made = beat().picture
    return made if now - made < 0.05 else now


def ease_out(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def ease(t):
    t = max(0.0, min(1.0, t))
    return 0.5 - 0.5 * math.cos(math.pi * t)


def pop(t):
    """0 to 1, a little past it, and back."""
    t = max(0.0, min(1.0, t)) - 1
    return 1 + 2.4 * t ** 3 + 1.4 * t ** 2


class Glide:
    """A point that travels to its goal like something with weight: it speeds up, slows down, never jumps, and
    keeps its flow when the goal changes on the way."""

    def __init__(self, at, quick=13.0):
        self.x, self.y, self.vx, self.vy, self.quick = at.x(), at.y(), 0.0, 0.0, quick

    def at(self):
        return QPointF(self.x, self.y)

    def swing(self, goal):
        """Set off in a soft arc instead of a straight line."""
        dx, dy = goal.x() - self.x, goal.y() - self.y
        if math.hypot(dx, dy) > 90:
            side = 0.17 * self.quick * (1 if dx >= 0 else -1)
            self.vx += dy * side
            self.vy -= dx * side

    def step(self, goal, dt):
        w, fall = self.quick, math.exp(-self.quick * dt)
        for axis, to in (("x", goal.x()), ("y", goal.y())):
            off, speed = getattr(self, axis) - to, getattr(self, "v" + axis)
            push = speed + w * off
            setattr(self, axis, to + (off + push * dt) * fall)
            setattr(self, "v" + axis, (speed - w * push * dt) * fall)

    def put(self, at, dt):
        """Held at this place, for example by the line it is drawing."""
        if dt > 0:
            self.vx += ((at.x() - self.x) / dt - self.vx) * 0.2
            self.vy += ((at.y() - self.y) / dt - self.vy) * 0.2
        self.x, self.y = at.x(), at.y()

    def speed(self):
        return math.hypot(self.vx, self.vy)


# -------------------------------------------------------------------- ink
def sample(path, gap=5.0, most=220):
    """Points at equal distances along a path."""
    n = int(max(8, min(most, path.length() / gap)))
    return [path.pointAtPercent(i / n) for i in range(n + 1)]


def ribbon(points, width, share=1.0, taper=26.0, gap=None):
    """Ink through evenly spaced points up to `share` of the way: it swells from a fine start and runs out into a
    fine end, like a real pen. Returns its outline and where the pen is."""
    last = len(points) - 1
    reach = max(0.0, min(1.0, share)) * last
    whole = int(reach)
    pts = points[:whole + 1]
    if reach > whole:
        pts.append(points[whole] + (points[whole + 1] - points[whole]) * (reach - whole))
    path = QPainterPath()
    path.setFillRule(Qt.WindingFill)
    tip = pts[-1]
    if len(pts) < 2:
        return path, tip
    gap = gap or max(0.5, math.hypot(points[1].x() - points[0].x(), points[1].y() - points[0].y()))
    left, right, end, half = [], [], len(pts) - 1, width / 2
    nx = ny = 0.0
    first = final = half * 0.5
    for i, a in enumerate(pts):
        b, c = pts[max(0, i - 1)], pts[min(end, i + 1)]
        dx, dy = c.x() - b.x(), c.y() - b.y()
        long = math.hypot(dx, dy)
        if long > 1e-6:
            nx, ny = -dy / long, dx / long
        near = min(1.0, i * gap / taper) if taper else 1.0
        far = min(1.0, (reach - min(i, reach)) * gap / taper) if taper else 1.0
        r = half * (0.46 + 0.54 * math.sqrt(near)) * (0.46 + 0.54 * math.sqrt(far))
        if taper:
            r *= 1 + 0.07 * math.sin(i * gap * 0.021)  # no hand presses evenly
        if i == 0:
            first = r
        final = r
        left.append(QPointF(a.x() + nx * r, a.y() + ny * r))
        right.append(QPointF(a.x() - nx * r, a.y() - ny * r))
    path.addPolygon(QPolygonF(right + left[::-1]))  # the same way round as the round ends
    path.closeSubpath()
    path.addEllipse(pts[0], first, first)
    path.addEllipse(tip, final, final)
    return path, tip


# -------------------------------------------------------------- dark plates
_shadows = {}


def shadow(p, box, radius=16, reach=26, strength=0.34):
    """A soft shadow around a rounded box. Made once, then stretched to any size."""
    key = (radius, reach, strength)
    edge = radius + reach
    if key not in _shadows:
        side = 2 * edge + 8
        image = QImage(side, side, QImage.Format_ARGB32_Premultiplied)
        image.fill(0)
        q = QPainter(image)
        q.setRenderHint(QPainter.Antialiasing)
        q.setPen(Qt.NoPen)
        for i in range(reach, 0, -1):
            q.setBrush(QColor.fromRgbF(0.07, 0.05, 0.03, strength * 2.6 * (1 - i / reach) ** 1.7 / reach))
            q.drawRoundedRect(QRectF(reach - i, reach - i, side - 2 * (reach - i), side - 2 * (reach - i)),
                              radius + i * 0.8, radius + i * 0.8)
        q.end()
        _shadows[key] = image
    image = _shadows[key]
    out = box.adjusted(-reach, -reach + 5, reach, reach + 5)
    ex, ey = min(edge + 0.0, out.width() / 2), min(edge + 0.0, out.height() / 2)
    xs, ys = (out.x(), out.x() + ex, out.right() - ex, out.right()), (out.y(), out.y() + ey, out.bottom() - ey, out.bottom())
    xs, ys = [round(x) for x in xs], [round(y) for y in ys]  # whole pixels: no seams between the pieces
    cut = (0, edge, image.width() - edge, image.width())
    p.save()
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform, False)
    for i in range(3):
        for j in range(3):
            if xs[i + 1] - xs[i] > 0.01 and ys[j + 1] - ys[j] > 0.01:
                p.drawImage(QRectF(xs[i], ys[j], xs[i + 1] - xs[i], ys[j + 1] - ys[j]), image,
                            QRectF(cut[i], cut[j], cut[i + 1] - cut[i], cut[j + 1] - cut[j]))
    p.restore()


def plate(p, box, radius=16, line=NIGHT_LINE, colour=NIGHT):
    shadow(p, box, radius)
    p.setPen(QPen(line, 1))
    p.setBrush(faded(colour, 0.975))
    p.drawRoundedRect(box, radius, radius)
