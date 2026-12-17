# penny_svg.py - reads the shapes a model writes as SVG, line by line, so a pen can draw each one stroke by stroke.
#
# Only plain shapes: no links, scripts, styles, images or files.
import math
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainterPath, QRadialGradient, QTransform

from penny_math import has_math, write

SHAPES = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text"}
TAGS = SHAPES | {"g", "tspan", "defs", "linearGradient", "radialGradient", "stop"}
TAG = re.compile(r"<(/?)([A-Za-z]+)((?:\s+[\w:.-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)\s*(/?)>")
ATTRIBUTE = re.compile(r"([\w:.-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
PASSED_ON = ("fill", "stroke", "stroke-width", "stroke-dasharray", "opacity", "fill-opacity", "stroke-opacity",
             "font-size", "font-weight", "font-style", "text-anchor", "stroke-linejoin")
ENTITIES = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&apos;": "'", "&#39;": "'", "&nbsp;": " "}
MAX_SHAPES = 600
_STYLE_KEYS = set(PASSED_ON) | {"stop-color", "stop-opacity"}


def number(value, default=0.0):
    found = NUMBER.match(str(value).strip()) if value is not None else None
    return float(found.group()) if found else default


def numbers(text):
    return [float(n) for n in NUMBER.findall(text or "")]


def colour(value, alpha=1.0):
    """A colour, or None for "none" and things that are no colour."""
    value = (value or "").strip()
    if not value or value.lower() in ("none", "transparent"):
        return None
    if found := re.match(r"rgba?\(([^)]*)\)", value, re.I):
        parts = numbers(found.group(1))
        if len(parts) < 3:
            return None
        c = QColor(*(int(max(0, min(255, p))) for p in parts[:3]))
        alpha *= parts[3] if len(parts) > 3 else 1
    else:
        if re.fullmatch(r"#[0-9a-fA-F]{8}", value):
            alpha *= int(value[7:], 16) / 255
            value = value[:7]
        c = QColor(value)
    if not c.isValid():
        return None
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def transform(text):
    out = QTransform()
    for name, inside in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        n = numbers(inside)
        if name == "translate" and n:
            out = QTransform().translate(n[0], n[1] if len(n) > 1 else 0) * out
        elif name == "scale" and n:
            out = QTransform().scale(n[0], n[1] if len(n) > 1 else n[0]) * out
        elif name == "rotate" and n:
            x, y = n[1:3] if len(n) > 2 else (0, 0)
            out = QTransform().translate(x, y).rotate(n[0]).translate(-x, -y) * out
        elif name == "matrix" and len(n) == 6:
            out = QTransform(*n) * out
        elif name == "skewX" and n:
            out = QTransform().shear(math.tan(math.radians(n[0])), 0) * out
    return out


# ------------------------------------------------------------- path data
def arc(path, start, rx, ry, turn, large, sweep, end):
    """An SVG arc as curves."""
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-6 or ry < 1e-6 or start == end:
        path.lineTo(end)
        return
    phi = math.radians(turn)
    c, s = math.cos(phi), math.sin(phi)
    dx, dy = (start.x() - end.x()) / 2, (start.y() - end.y()) / 2
    x1, y1 = c * dx + s * dy, -s * dx + c * dy
    small = x1 ** 2 / rx ** 2 + y1 ** 2 / ry ** 2
    if small > 1:
        rx, ry = rx * math.sqrt(small), ry * math.sqrt(small)
    below = rx ** 2 * y1 ** 2 + ry ** 2 * x1 ** 2
    k = math.sqrt(max(0, (rx ** 2 * ry ** 2 - below) / below)) * (-1 if bool(large) == bool(sweep) else 1)
    cx1, cy1 = k * rx * y1 / ry, -k * ry * x1 / rx
    cx = c * cx1 - s * cy1 + (start.x() + end.x()) / 2
    cy = s * cx1 + c * cy1 + (start.y() + end.y()) / 2
    a = math.atan2((y1 - cy1) / ry, (x1 - cx1) / rx)
    b = math.atan2((-y1 - cy1) / ry, (-x1 - cx1) / rx) - a
    if sweep and b < 0:
        b += math.tau
    elif not sweep and b > 0:
        b -= math.tau
    steps = max(1, math.ceil(abs(b) / (math.pi / 2)))
    d = b / steps
    pull = 4 / 3 * math.tan(d / 4)

    def spot(angle, ex=0.0, ey=0.0):
        x, y = math.cos(angle) + ex, math.sin(angle) + ey
        return QPointF(cx + c * rx * x - s * ry * y, cy + s * rx * x + c * ry * y)

    for i in range(steps):
        p, q = a + i * d, a + (i + 1) * d
        path.cubicTo(spot(p, -pull * math.sin(p), pull * math.cos(p)), spot(q, pull * math.sin(q), -pull * math.cos(q)), spot(q))


def path_from(data):
    path, at, first, last, command = QPainterPath(), QPointF(), QPointF(), None, None
    tokens = re.findall(r"[A-Za-z]|" + NUMBER.pattern, data or "")
    i = 0
    need = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "t": 2, "a": 7, "z": 0}

    def arcs_split(k):  # arc flags may be written without spaces: "a5 5 0 01 10 0"
        values, j = [], k
        while len(values) < 7 and j < len(tokens) and not tokens[j].isalpha():
            token = tokens[j]
            while len(values) in (3, 4) and token[:1] in "01" and len(token) > 1 and token[1:2] != ".":
                values.append(float(token[0]))
                token = token[1:]
            if token and len(values) < 7:
                values.append(float(token))
            j += 1
        return values, j

    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
        if command is None or command.lower() not in need:
            break
        kind, here = command.lower(), command.islower()
        if kind == "z":
            path.closeSubpath()
            at, last = QPointF(first), None
            if i < len(tokens) and not tokens[i].isalpha():
                break
            continue
        if kind == "a":
            n, i = arcs_split(i)
        else:
            n = []
            while len(n) < need[kind] and i < len(tokens) and not tokens[i].isalpha():
                n.append(float(tokens[i]))
                i += 1
        if len(n) < need[kind]:
            break  # still being written, or broken: keep what there is

        def p(k):
            return QPointF(n[k], n[k + 1]) + (at if here else QPointF())

        if kind == "m":
            at = p(0)
            first = QPointF(at)
            path.moveTo(at)
            command, last = "l" if here else "L", None
        elif kind in "lhv":
            at = p(0) if kind == "l" else (
                QPointF(n[0] + (at.x() if here else 0), at.y()) if kind == "h" else QPointF(at.x(), n[0] + (at.y() if here else 0)))
            path.lineTo(at)
            last = None
        elif kind in "cs":
            a = p(0) if kind == "c" else at * 2 - last[1] if last and last[0] == "c" else at
            b, end = (p(2), p(4)) if kind == "c" else (p(0), p(2))
            path.cubicTo(a, b, end)
            at, last = end, ("c", b)
        elif kind in "qt":
            a = p(0) if kind == "q" else at * 2 - last[1] if last and last[0] == "q" else at
            end = p(2) if kind == "q" else p(0)
            path.quadTo(a, end)
            at, last = end, ("q", a)
        elif kind == "a":
            end = p(5)
            arc(path, at, n[0], n[1], n[2], n[3], n[4], end)
            at, last = end, None
    return path


# ---------------------------------------------------------------- shapes
class Shape:
    """One thing to draw: an outline, what fills it, or words."""

    def __init__(self, tag, look, path, gradients):
        self.tag, self.id = tag, look.get("id")
        alpha = number(look.get("opacity"), 1.0)
        fill = look.get("fill", "#000000" if tag not in ("line", "polyline") else "none")
        self.fill = self.paint_for(fill, alpha * number(look.get("fill-opacity"), 1.0), path, gradients)
        self.stroke = colour(look.get("stroke"), alpha * number(look.get("stroke-opacity"), 1.0))
        self.width = number(look.get("stroke-width"), 1.0) if self.stroke else 0.0
        if self.width <= 0:
            self.stroke = None
        self.dash = [n for n in numbers(look.get("stroke-dasharray", "")) if n > 0][:6]
        self.round = look.get("stroke-linejoin") != "miter"
        self.path = path
        self.words, self.font, self.at, self.turn = "", None, None, 0.0
        self.maths = None  # its words laid out, when there are formulas in them

    @staticmethod
    def paint_for(value, alpha, path, gradients):
        """A colour or a gradient."""
        if found := re.match(r"url\(\s*#([\w-]+)\s*\)", value or ""):
            made = gradients.get(found.group(1))
            return made(path.boundingRect(), alpha) if made else None
        return colour(value, alpha)

    def flat(self):
        """One colour that stands for its fill."""
        if self.fill is None or isinstance(self.fill, QColor):
            return self.fill
        stops = self.fill.stops()
        return stops[len(stops) // 2][1] if stops else None


class Reader:
    """Takes the picture line by line; every finished shape is handed out once, in its place."""

    def __init__(self, width=1.0, family="Segoe UI", bold=False):
        self.scale = width  # from its units to the screen
        self.family, self.bold = family, bold
        self.open = []  # (tag, looks passed on, transform)
        self.gradients, self.gradient = {}, None
        self.count = 0
        self.text = None  # [looks, transform, [(x, y, words, looks)], x, y]

    def read(self, line):
        out, at = [], 0
        for m in TAG.finditer(line):
            self.said(line[at:m.start()])
            at = m.end()
            closing, tag, inside, alone = m.groups()
            if tag not in TAGS:
                continue
            if closing:
                out += self.close(tag)
                continue
            look = {n: a or b for n, a, b in ATTRIBUTE.findall(inside)}
            if "style" in look:
                for decl in look["style"].split(";"):
                    k, sep, v = decl.partition(":")
                    k, v = k.strip(), v.strip()
                    if sep and k in _STYLE_KEYS and k not in look:
                        look[k] = v
            out += self.start(tag, look)
            if alone and tag not in ("stop",):
                out += self.close(tag)
        self.said(line[at:])
        if self.text is not None and (self.text[2]) and "</text" not in line and "<text" in line and "<tspan" not in line:
            out += self.close("text")  # the end tag was forgotten
        return out

    def passed_on(self):
        return (dict(self.open[-1][1]), QTransform(self.open[-1][2])) if self.open else ({}, QTransform())

    def start(self, tag, look):
        looks, place = self.passed_on()
        looks.update({k: v for k, v in look.items() if k in PASSED_ON and k != "opacity"})
        if "opacity" in look:
            looks["opacity"] = str(number(looks.get("opacity"), 1.0) * number(look["opacity"], 1.0))
        if "transform" in look:
            place = transform(look["transform"]) * place
        if tag in ("g", "defs"):
            self.open.append((tag, looks, place))
        elif tag in ("linearGradient", "radialGradient"):
            self.gradient = (tag, look, [])
            if "id" in look:
                self.gradients[look["id"]] = self.maker(*self.gradient)
        elif tag == "stop" and self.gradient:
            c = colour(look.get("stop-color", "#000"), number(look.get("stop-opacity"), 1.0))
            where = number(look.get("offset")) / (100 if "%" in look.get("offset", "") else 1)
            if c:
                self.gradient[2].append((max(0.0, min(1.0, where)), c))
        elif tag == "text":
            self.text = [{**looks, "id": look.get("id")}, place, [], number(look.get("x")), number(look.get("y"))]
        elif tag == "tspan" and self.text:
            size = number(self.text[0].get("font-size"), 16)
            if "x" in look:
                self.text[3] = number(look["x"])
            if "y" in look:
                self.text[4] = number(look["y"])
            if "dy" in look:
                self.text[4] += number(look["dy"]) * (size if "em" in look["dy"] else 1)
            self.text.append({k: v for k, v in look.items() if k in PASSED_ON})
        elif tag in SHAPES and not any(o[0] == "defs" for o in self.open):
            return self.shape(tag, {**look, **looks}, place)
        return []

    def close(self, tag):
        if tag in ("g", "defs") and any(o[0] == tag for o in self.open):
            while self.open.pop()[0] != tag:
                pass
        elif tag in ("linearGradient", "radialGradient"):
            self.gradient = None
        elif tag == "tspan" and self.text and len(self.text) > 5:
            self.text.pop()
        elif tag == "text" and self.text:
            (looks, place, rows, *_), self.text = self.text, None
            return [s for x, y, words, more in rows if (s := self.written({**looks, **more}, place, x, y, words))]
        return []

    def said(self, words):
        if self.text is None or not words.strip():
            return
        for entity, letter in ENTITIES.items():
            words = words.replace(entity, letter)
        looks = self.text[5] if len(self.text) > 5 else {}
        self.text[2].append((self.text[3], self.text[4], " ".join(words.split()), looks))

    @staticmethod
    def maker(tag, look, stops):
        def make(box, alpha):
            def at(name, default, start, size):
                value = look.get(name, default)
                if look.get("gradientUnits") == "userSpaceOnUse" and "%" not in value:
                    return number(value)
                return start + size * number(value) / (100 if "%" in value else 1)

            if not stops:
                return None
            if tag == "linearGradient":
                g = QLinearGradient(at("x1", "0%", box.x(), box.width()), at("y1", "0%", box.y(), box.height()),
                                    at("x2", "100%", box.x(), box.width()), at("y2", "0%", box.y(), box.height()))
            else:
                cx, cy = at("cx", "50%", box.x(), box.width()), at("cy", "50%", box.y(), box.height())
                rad = max(0.1, at("r", "50%", 0, max(box.width(), box.height())))
                fx = at("fx", look.get("cx", "50%"), box.x(), box.width()) if "fx" in look else cx
                fy = at("fy", look.get("cy", "50%"), box.y(), box.height()) if "fy" in look else cy
                g = QRadialGradient(cx, cy, rad, fx, fy)
            for where, c in stops:
                c = QColor(c)
                c.setAlphaF(c.alphaF() * alpha)
                g.setColorAt(where, c)
            return g

        return make

    def shape(self, tag, look, place):
        if self.count >= MAX_SHAPES:
            return []
        path = QPainterPath()
        if tag == "path":
            path = path_from(look.get("d"))
        elif tag == "rect":
            w, h = number(look.get("width")), number(look.get("height"))
            rx = number(look.get("rx"), number(look.get("ry")))
            ry = number(look.get("ry"), rx)
            box = QRectF(number(look.get("x")), number(look.get("y")), w, h)
            if w > 0 and h > 0:
                path.addRoundedRect(box, min(rx, w / 2), min(ry, h / 2)) if rx or ry else path.addRect(box)
        elif tag in ("circle", "ellipse"):
            r = number(look.get("r"))
            rx, ry = (r, r) if tag == "circle" else (number(look.get("rx")), number(look.get("ry")))
            if rx > 0 and ry > 0:
                path.addEllipse(QPointF(number(look.get("cx")), number(look.get("cy"))), rx, ry)
        elif tag == "line":
            path.moveTo(number(look.get("x1")), number(look.get("y1")))
            path.lineTo(number(look.get("x2")), number(look.get("y2")))
        else:
            n = numbers(look.get("points"))
            for k in range(0, len(n) - 1, 2):
                path.lineTo(n[k], n[k + 1]) if k else path.moveTo(n[k], n[k + 1])
            if tag == "polygon" and n:
                path.closeSubpath()
        if path.isEmpty():
            return []
        shape = Shape(tag, look, path, self.gradients)
        return self.placed(shape, place)

    def written(self, look, place, x, y, words):
        size = number(look.get("font-size"), 16)
        font = QFont(self.family)
        font.setPixelSize(max(6, round(size * self.scale)))
        weight = look.get("font-weight", "")
        if self.bold or weight in ("bold", "bolder") or number(weight) >= 600:
            font.setWeight(QFont.Bold)
        font.setItalic(look.get("font-style") == "italic")
        maths = write(words, font) if has_math(words) else None
        wide = (maths.wide if maths else QFontMetricsF(font).horizontalAdvance(words)) / self.scale
        x -= {"middle": wide / 2, "end": wide}.get(look.get("text-anchor", ""), 0)
        path = QPainterPath()
        up, down = (max(size * 0.95, maths.up / self.scale), max(size * 0.3, maths.down / self.scale)) if maths else (size * 0.95, size * 0.3)
        path.addRect(QRectF(x, y - up, wide, up + down))
        shape = Shape("text", look, path, self.gradients)
        shape.stroke = None
        shape.words, shape.font, shape.at, shape.maths = words, font, QPointF(x, y), maths
        return (self.placed(shape, place) or [None])[0]

    def placed(self, shape, place):
        """On the screen: its place in the groups, then the size of the picture."""
        if self.count >= MAX_SHAPES:
            return []
        self.count += 1
        whole = place * QTransform().scale(self.scale, self.scale)
        grow = math.sqrt(abs(whole.determinant()))
        shape.path = whole.map(shape.path)
        shape.width *= grow
        shape.grow = grow
        if shape.fill is not None and not isinstance(shape.fill, QColor):
            shape.fill = self.moved(shape.fill, whole, grow)
        if shape.at is not None:
            shape.at = whole.map(shape.at)
            shape.turn = math.degrees(math.atan2(whole.m12(), whole.m11()))
        return [shape]

    @staticmethod
    def moved(gradient, whole, grow):
        if isinstance(gradient, QLinearGradient):
            out = QLinearGradient(whole.map(gradient.start()), whole.map(gradient.finalStop()))
        else:
            out = QRadialGradient(whole.map(gradient.center()), gradient.radius() * grow, whole.map(gradient.focalPoint()))
        out.setStops(gradient.stops())
        return out


def join_style(shape):
    return Qt.RoundJoin if shape.round else Qt.MiterJoin
