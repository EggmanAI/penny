# penny_math.py - maths the way you write it on paper: small raised powers, stacked fractions, real roots.
#
# Reads the everyday part of LaTeX ("$\frac{a}{b} + e^{x^2}$", with or without backslashes) and lays it out in any font,
# so it can be written by hand in chalk. `spoken()` says it in words, `plain()` puts it in one line of ordinary letters.
import re

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QFont, QFontMetricsF, QPainterPath, QPainterPathStroker

GREEK = dict(zip(
    "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau phi chi psi omega "
    "Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split(),
    "α β γ δ ε ζ η θ ι κ λ μ ν ξ π ρ σ τ φ χ ψ ω Γ Δ Θ Λ Ξ Π Σ Φ Ψ Ω".split()))
SIGNS = {
    "times": "×", "cdot": "·", "div": "÷", "pm": "±", "mp": "∓", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠",
    "approx": "≈", "equiv": "≡", "sim": "~", "propto": "∝", "infty": "∞", "to": "→", "rightarrow": "→", "Rightarrow": "⇒", "implies": "⇒",
    "leftarrow": "←", "iff": "⇔", "partial": "∂", "nabla": "∇", "in": "∈", "notin": "∉", "subset": "⊂", "cup": "∪", "cap": "∩",
    "forall": "∀", "exists": "∃", "angle": "∠", "degree": "°", "circ": "°", "perp": "⊥", "parallel": "∥", "triangle": "△",
    "ldots": "…", "cdots": "…", "dots": "…", "prime": "′", "emptyset": "∅", "therefore": "∴", "hbar": "ℏ", "rightleftharpoons": "⇌"}
BIG = {"sum": "∑", "prod": "∏", "int": "∫", "oint": "∮"}
WORDS = {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "ln", "log", "exp", "lim", "min", "max", "det", "gcd", "mod"}
SKIP = {"left", "right", "displaystyle", "quad", "qquad", "limits", "big", "Big", "bigg", "Bigg", ",", ";", "!", ":"}
TEXT = {"text", "mathrm", "textbf", "mathbf", "operatorname", "mathit", "textit"}
BARE = GREEK.keys() | BIG.keys() | WORDS | {"frac", "sqrt", "infty", "times", "cdot", "approx", "theta", "leq", "geq", "neq"}
SPACED = set("=+−×÷±∓≤≥≠≈≡∝→⇒←⇔<>∈∉⊂∪∩⇌:")
TOKEN = re.compile(r"\\([A-Za-z]+|.)|([A-Za-z]+)|(\d+(?:[.,]\d+)*)|(\s+)|(.)", re.S)
PIECE = re.compile(r"\$\$?(?!\d[\d.,]*\s+[A-Za-z]{2,})(.+?)\$\$?", re.S)  # but not "from $5 to $10"
# Maths that came without dollars: x^2, a_1, sqrt(2), e^(x+1)
LOOSE = re.compile(
    r"(?:\\?sqrt\s*(?:\([^()]*\)|\{[^{}]*\})|\\frac\s*\{[^{}]*\}\s*\{[^{}]*\}|[A-Za-z0-9πθ∫∑)\]]+(?:\^(?:\{[^{}]*\}|\([^()]*\)|[-−]?\w+|[A-Za-zπθ])|"
    r"(?<![A-Za-z]{2})_(?:\{[^{}]*\}|\w(?!\w)))+)")


# ---------------------------------------------------------------- reading
class Reader:
    def __init__(self, source):
        self.tokens = []
        for command, word, digits, space, other in TOKEN.findall(source.replace("-", "−").replace("**", "^")):
            if command:
                self.tokens.append(("\\", command))
            elif word:
                # without a backslash: "sqrt", "pi" and "sin" are names, anything else is letters
                self.tokens += [("\\", word)] if word in BARE else [("a", letter) for letter in word]
            elif digits:
                self.tokens.append(("0", digits))
            elif other:
                self.tokens.append((other, other))
        self.at = 0

    def peek(self):
        return self.tokens[self.at] if self.at < len(self.tokens) else ("", "")

    def next(self):
        token = self.peek()
        self.at += 1
        return token

    def row(self, until=""):
        """Everything up to a closing bracket, as a list of nodes."""
        out = []
        while self.at < len(self.tokens):
            kind, value = self.peek()
            if until and kind == until:
                self.at += 1
                break
            if kind in ("^", "_"):
                self.at += 1
                base = out.pop() if out else ("chars", "")
                up, down = (base[2], base[3]) if base[0] == "scripts" else (None, None)
                base = base[1] if base[0] == "scripts" else base
                inside = self.argument(loose=True)
                out.append(("scripts", base, inside, down) if kind == "^" else ("scripts", base, up, inside))
                continue
            if kind == "′" or kind == "'":
                self.at += 1
                base = out.pop() if out else ("chars", "")
                out.append(("scripts", base, ("chars", "′"), None))
                continue
            node = self.one()
            if node is not None:
                out.append(node)
        return ("row", out)

    def argument(self, loose=False):
        """{...}, or the one thing that follows. `loose`: (...) counts too, without its brackets, as in e^(x+1)."""
        kind, _ = self.peek()
        if kind == "{":
            self.at += 1
            return self.row("}")
        if loose and kind == "(":
            self.at += 1
            return self.row(")")
        if loose and kind in ("−", "+"):
            self.at += 1
            return ("row", [("chars", kind), self.one() or ("chars", "")])
        return self.one() or ("chars", "")

    def one(self):
        kind, value = self.next()
        if kind == "{":
            return self.row("}")
        if kind == "}":
            return None
        if kind != "\\" and value in BIG.values():
            return ("big", value)
        if kind != "\\":
            return ("sign", value) if value in SPACED else ("chars", "·" if value == "*" else value)
        if value in GREEK:
            return ("chars", GREEK[value])
        if value in SIGNS:
            return ("sign", SIGNS[value]) if SIGNS[value] in SPACED else ("chars", SIGNS[value])
        if value in BIG:
            return ("big", BIG[value])
        if value in WORDS:
            return ("word", value)
        if value == "begin":
            return self.grid()
        if value in ("frac", "dfrac", "tfrac"):
            return ("frac", self.argument(), self.argument())
        if value == "sqrt":
            degree = None
            if self.peek()[0] == "[":
                self.at += 1
                degree = self.row("]")
            return ("root", self.argument(loose=True), degree)
        if value in TEXT:
            return ("word", self.raw())
        if value in ("vec", "overline", "bar", "hat"):
            return ("over", self.argument(), value)
        if value in SKIP or not value.isalpha():
            return ("chars", value) if value in "{}%$&#_" else None
        return ("word", value)  # unknown: at least readable

    def grid(self):
        """\\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}, also bmatrix, vmatrix, cases and aligned lines."""
        name, deep, rows, cell = self.raw().strip("*"), 0, [[]], []
        while self.at < len(self.tokens):
            token = self.next()
            if token == ("\\", "begin"):
                deep += 1
            elif token == ("\\", "end"):
                if not deep:
                    self.raw()
                    break
                deep -= 1
            if not deep and token[0] == "&":
                rows[-1].append(cell)
                cell = []
            elif not deep and token == ("\\", "\\"):
                rows[-1].append(cell)
                rows, cell = [*rows, []], []
            else:
                cell.append(token)
        rows[-1].append(cell)

        def read_cell(tokens):
            inner = Reader("")
            inner.tokens = tokens
            return inner.row()

        return ("grid", [[read_cell(c) for c in r] for r in rows if any(r)], name)

    def raw(self):
        if self.peek()[0] != "{":
            return self.next()[1]
        self.at += 1
        out, deep = [], 1
        while self.at < len(self.tokens):
            kind, value = self.next()
            deep += (kind == "{") - (kind == "}")
            if not deep:
                break
            out.append(value)
        return "".join(out)


def read(source):
    return Reader(simple(source)).row()


# ----------------------------------------------------------------- laying out
class Box:
    """Something written: its path, how wide it is, and how far it goes above and below the line."""

    def __init__(self, path, wide, up, down):
        self.path, self.wide, self.up, self.down = path, wide, up, down


def line(a, b, thick):
    path, pen = QPainterPath(a), QPainterPathStroker()
    for q in b if isinstance(b, list) else [b]:
        path.lineTo(q)
    pen.setWidth(thick)
    pen.setCapStyle(pen.capStyle().RoundCap)
    pen.setJoinStyle(pen.joinStyle().RoundJoin)
    return pen.createStroke(path)


class Writer:
    def __init__(self, font):
        self.font = font
        self.size = float(font.pixelSize() if font.pixelSize() > 0 else QFontMetricsF(font).height() * 0.75)
        self.metrics = {}

    def letters(self, text, size, shift=0.0):
        if size not in self.metrics:
            font = QFont(self.font)
            font.setPixelSize(max(6, round(size)))
            self.metrics[size] = font, QFontMetricsF(font)
        font, m = self.metrics[size]
        path = QPainterPath()
        path.addText(QPointF(0, shift), font, text)
        box = path.boundingRect()
        if box.isEmpty():
            return Box(path, m.horizontalAdvance(text), size * 0.5, 0)
        return Box(path, max(m.horizontalAdvance(text), box.right() + size * 0.03), max(size * 0.45, -box.top()), max(0.0, box.bottom()))

    def lay(self, node, size):
        return getattr(self, "lay_" + node[0])(node, size)

    def join(self, boxes, size, gap=0.0):
        path, x, up, down = QPainterPath(), 0.0, size * 0.5, 0.0
        path.setFillRule(path.fillRule().WindingFill)
        for box in boxes:
            path.addPath(box.path.translated(x, 0))
            x += box.wide + gap
            up, down = max(up, box.up), max(down, box.down)
        return Box(path, max(0.0, x - gap), up, down)

    def lay_row(self, node, size):
        out, before = [], None
        for item in node[1]:
            box = self.lay(item, size)
            space = 0.0
            kind = item[0] if item[0] != "scripts" else item[1][0]
            alone = item[0] == "sign" and item[1] in "+−±" and before in (None, "sign", "minus")  # the minus of "−5", not of "3 − 5"
            if item[0] == "sign":
                space = 0.0 if before is None else 0.22
            elif before in ("sign", "minus"):
                space = 0.22 if before == "sign" else 0.03
            elif kind in ("word", "big") or before in ("word", "big"):
                space = 0.16 if before is not None else 0.0
            elif kind in ("frac", "root") or before in ("frac",):
                space = 0.10
            if space:
                out.append(Box(QPainterPath(), size * space, 0, 0))
            out.append(box)
            if item == ("chars", ","):
                out.append(Box(QPainterPath(), size * 0.2, 0, 0))
            before = "minus" if alone else "sign" if item[0] == "sign" else None if item in (("chars", ","), ("chars", "(")) else kind
        return self.fit(node, self.join(out, size, size * 0.015), size)

    def fit(self, node, box, size):
        """Brackets as high as what they hold."""
        items = node[1]
        tall = max([self.lay(i, size).up + self.lay(i, size).down for i in items if i[0] in ("frac", "big", "root")] or [0])
        if tall < size * 1.15 or not any(i == ("chars", "(") for i in items):
            return box
        out, depth = [], []
        for i, item in enumerate(items):
            if item == ("chars", "("):
                depth.append(i)
        boxes = [self.lay(i, size) for i in items]
        for i, item in enumerate(items):
            base = item[1] if item[0] == "scripts" else item
            if base in (("chars", "("), ("chars", ")")):
                middle, half = size * 0.28, tall * 0.56
                bow = size * 0.20
                path = QPainterPath(QPointF(bow if base[1] == "(" else 0, -middle - half))
                path.quadTo(QPointF(-bow * 0.6 if base[1] == "(" else bow * 1.6, -middle), QPointF(bow if base[1] == "(" else 0, -middle + half))
                pen = QPainterPathStroker()
                pen.setWidth(size * 0.055)
                pen.setCapStyle(pen.capStyle().RoundCap)
                big = Box(pen.createStroke(path), bow * 1.35, middle + half, half - middle)
                boxes[i] = self.scripts(big, item[2], item[3], size) if item[0] == "scripts" else big
            out += [boxes[i], Box(QPainterPath(), size * (0.14 if item[0] in ("sign", "frac", "word") or
                                                          (i + 1 < len(items) and items[i + 1][0] in ("sign", "frac")) else 0.02), 0, 0)]
        return self.join(out, size)

    def lay_chars(self, node, size):
        return self.letters(node[1], size) if node[1] else Box(QPainterPath(), 0, 0, 0)

    lay_sign = lay_chars
    lay_word = lay_chars

    def lay_big(self, node, size):
        box = self.letters(node[1], size * 1.55)
        inside = box.path.boundingRect()
        drop = -size * 0.30 - inside.center().y()  # in the middle of the line
        return Box(box.path.translated(0, drop), box.wide, -(inside.top() + drop), inside.bottom() + drop)

    def lay_scripts(self, node, size):
        _, base, up, down = node
        body = self.lay(base, size)
        if base[0] == "big" and base[1] in "∑∏" or base == ("word", "lim"):
            return self.stacked(body, up, down, size)
        return self.scripts(body, up, down, size, base[0] == "big")

    def scripts(self, body, up, down, size, big=False):
        small = max(size * 0.62, 9.0)
        path = QPainterPath(body.path)
        path.setFillRule(path.fillRule().WindingFill)
        wide, high, low, x = body.wide, body.up, body.down, body.wide + size * 0.05
        if up:
            box = self.lay(up, small)
            rise = max(size * 0.42 + box.down, body.up - small * 0.34 + box.down)
            path.addPath(box.path.translated(x, -rise))
            wide, high = max(wide, x + box.wide), max(high, rise + box.up)
        if down:
            box = self.lay(down, small)
            drop = max(size * 0.20, body.down + small * 0.10 if big else size * 0.20) + max(0.0, box.up - small * 0.75)
            path.addPath(box.path.translated(x - (size * 0.22 if big else 0), drop))
            wide, low = max(wide, x + box.wide), max(low, drop + box.down)
        return Box(path, wide + size * 0.03, high, low)

    def stacked(self, body, up, down, size):
        small = max(size * 0.56, 9.0)
        over, under = self.lay(up, small) if up else None, self.lay(down, small) if down else None
        wide = max(b.wide for b in (body, over, under) if b)
        path = body.path.translated((wide - body.wide) / 2, 0)
        high, low = body.up, body.down
        if over:
            y = -(body.up + size * 0.12 + over.down)
            path.addPath(over.path.translated((wide - over.wide) / 2, y))
            high = -y + over.up
        if under:
            y = body.down + size * 0.14 + under.up
            path.addPath(under.path.translated((wide - under.wide) / 2, y))
            low = y + under.down
        return Box(path, wide, high, low)

    def lay_frac(self, node, size):
        small = max(size * 0.82, 10.0)
        top, under = self.lay(node[1], small), self.lay(node[2], small)
        wide, middle, gap = max(top.wide, under.wide) + size * 0.24, size * 0.30, size * 0.17
        path = QPainterPath()
        path.setFillRule(path.fillRule().WindingFill)
        path.addPath(line(QPointF(0, -middle + size * 0.015), QPointF(wide, -middle - size * 0.02), size * 0.06))
        rise, drop = middle + gap + top.down, -middle + gap + under.up
        path.addPath(top.path.translated((wide - top.wide) / 2, -rise))
        path.addPath(under.path.translated((wide - under.wide) / 2, drop))
        return Box(path, wide, rise + top.up, drop + under.down)

    def lay_grid(self, node, size):
        _, rows, name = node
        boxes = [[self.lay(c, size * 0.92) for c in r] for r in rows]
        if not boxes:
            return Box(QPainterPath(), 0, 0, 0)
        count = max(len(r) for r in boxes)
        wide = [max([r[k].wide for r in boxes if k < len(r)] + [0]) for k in range(count)]
        left = name in ("cases", "aligned", "align", "split")
        gap, air = size * (0.5 if left else 0.62), size * 0.34
        path, y = QPainterPath(), 0.0
        path.setFillRule(path.fillRule().WindingFill)
        for r in boxes:
            up, down = max(b.up for b in r), max(b.down for b in r)
            y, x = y + up, 0.0
            for k, b in enumerate(r):
                path.addPath(b.path.translated(x + (0 if left else (wide[k] - b.wide) / 2), y))
                x += wide[k] + gap
            y += down + air
        high, across = y - air, sum(wide) + gap * (count - 1)
        rise = high / 2 + size * 0.28  # its middle on the middle of the line
        path.translate(0, -rise)
        edge, t, pad = size * 0.16, size * 0.06, size * 0.10
        top, end = -rise - pad, high - rise + pad
        out = QPainterPath()
        out.setFillRule(out.fillRule().WindingFill)
        marks = {"pmatrix": "()", "bmatrix": "[]", "vmatrix": "||", "Bmatrix": "[]", "cases": "{"}.get(name, "")
        inside = edge * 1.9 if marks else 0.0
        out.addPath(path.translated(inside, 0))
        for side, mark in enumerate(marks):
            x, bend = (0.0, edge) if side == 0 else (inside * 2 + across, -edge)
            middle = (top + end) / 2
            if mark in "()":
                curve = QPainterPath(QPointF(x + bend, top))
                curve.cubicTo(QPointF(x - bend * 0.35, top + (end - top) * 0.3), QPointF(x - bend * 0.35, end - (end - top) * 0.3), QPointF(x + bend, end))
            elif mark == "{":
                curve = QPainterPath(QPointF(x + bend, top))
                curve.cubicTo(QPointF(x, top), QPointF(x + bend, middle), QPointF(x - bend * 0.3, middle))
                curve.cubicTo(QPointF(x + bend, middle), QPointF(x, end), QPointF(x + bend, end))
            else:
                curve = QPainterPath(QPointF(x + (bend if mark in "[]" else bend * 0.4), top))
                curve.lineTo(x + (0 if mark in "[]" else bend * 0.4), top)
                curve.lineTo(x + (0 if mark in "[]" else bend * 0.4), end)
                curve.lineTo(x + (bend if mark in "[]" else bend * 0.4), end)
            pen = QPainterPathStroker()
            pen.setWidth(t)
            pen.setCapStyle(pen.capStyle().RoundCap)
            pen.setJoinStyle(pen.joinStyle().RoundJoin)
            out.addPath(pen.createStroke(curve))
        return Box(out, across + inside * (2 if len(marks) == 2 else 1) + size * 0.06, -top, end)

    def lay_root(self, node, size):
        inside = self.lay(node[1], size)
        high, low, hook = inside.up + size * 0.16, max(inside.down, size * 0.03), size * 0.46
        path = line(QPointF(0, -size * 0.28), [QPointF(hook * 0.26, -size * 0.36), QPointF(hook * 0.56, low + size * 0.02),
                                               QPointF(hook, -high), QPointF(hook + inside.wide + size * 0.14, -high - size * 0.01)], size * 0.06)
        path.setFillRule(path.fillRule().WindingFill)
        path.addPath(inside.path.translated(hook + size * 0.06, 0))
        wide, up = hook + inside.wide + size * 0.18, high + size * 0.04
        if node[2] is not None:
            degree = self.lay(node[2], size * 0.5)
            shift = max(0.0, degree.wide - hook * 0.42)
            path.translate(shift, 0)
            path.addPath(degree.path.translated(0, -size * 0.50))
            wide, up = wide + shift, max(up, size * 0.50 + degree.up)
        return Box(path, wide, up, low)

    def lay_over(self, node, size):
        box = self.lay(node[1], size)
        path, y, w = QPainterPath(box.path), -box.up - size * 0.12, box.wide
        if node[2] == "hat":
            path.addPath(line(QPointF(w * 0.2, y), [QPointF(w * 0.5, y - size * 0.16), QPointF(w * 0.8, y)], size * 0.05))
        else:
            path.addPath(line(QPointF(0, y), QPointF(w, y), size * 0.05))
        if node[2] == "vec":
            path.addPath(line(QPointF(w - size * 0.13, y - size * 0.09), [QPointF(w, y), QPointF(w - size * 0.13, y + size * 0.09)], size * 0.05))
        return Box(path, w, box.up + size * 0.24, box.down)


# --------------------------------------------------------------------- use
HIGH = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱˣʸ", "0123456789+-=()nixy")
DEEP = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₓᵢⱼₙ", "0123456789+-=()aexijn")


def typed(text):
    """Small letters that were typed as such ("x²", "H₂O", "∫₀²") become real ones."""
    text = re.sub("[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱˣʸ]+", lambda m: "^{" + m.group().translate(HIGH) + "}", text)
    return re.sub("[₀-₎ₐₑₓᵢⱼₙ]+", lambda m: "_{" + m.group().translate(DEEP) + "}", text)


BOARD_LETTERS = {"R": "\u211d", "N": "\u2115", "Z": "\u2124", "Q": "\u211a", "C": "\u2102", "P": "\u2119"}


def simple(text):
    """\\mathbb{R} and other letters in a special hand."""
    text = re.sub(r"\\mathbb\s*(?:\{\s*(\w)\s*\}|(\w))", lambda m: BOARD_LETTERS.get(m[1] or m[2], m[1] or m[2]), text)
    return re.sub(r"\\(?:mathcal|mathscr|mathfrak|boldsymbol|bm|vec\s*\\mathbf)\s*(\{)", r"\1", text)


def has_math(text):
    return bool(PIECE.search(text) or LOOSE.search(typed(text)))


def parts(text):
    """[(is it maths, text)] of one line."""
    out, at, text = [], 0, typed(text)
    for m in (PIECE if PIECE.search(text) else LOOSE).finditer(text):
        if m.start() > at:
            out.append((False, text[at:m.start()]))
        out.append((True, m.group(1) if m.re is PIECE else m.group()))
        at = m.end()
    if at < len(text):
        out.append((False, text[at:]))
    return out


def write(text, font):
    """One line of words and maths as a Box, on the line y = 0."""
    writer, boxes = Writer(font), []
    for maths, piece in parts(text):
        if maths:
            boxes.append(writer.lay(read(piece), writer.size))
        else:
            box = writer.letters(piece, writer.size)
            box.wide = writer.metrics[writer.size][1].horizontalAdvance(piece)  # with the spaces at its ends
            boxes.append(box)
    return writer.join(boxes, writer.size)


def bounds(box, at):
    return QRectF(at.x(), at.y() - box.up, box.wide, box.up + box.down)


RAISED = str.maketrans("0123456789+-−=()nixyab", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿⁱˣʸᵃᵇ")
LOWERED = str.maketrans("0123456789+-−=()aexijn", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎ₐₑₓᵢⱼₙ")


def flat(node):
    kind = node[0]
    if kind == "row":
        out = ""
        for item in node[1]:
            piece = flat(item)
            close = item[0] == "sign" and item[1] in "+−±" and (not out or out.rstrip()[-1] in "=<>≤≥≈→,(")
            out += piece if close else f" {piece} " if item[0] == "sign" else piece + (" " if item[0] == "word" or piece == "," else "")
        return " ".join(out.split())
    if kind == "scripts":
        up, down = (flat(n) if n else "" for n in node[2:4])
        small = down.replace(" ", "").translate(LOWERED) if down else ""
        high = up.replace(" ", "").translate(RAISED) if up else ""
        if any(c.isascii() and c.isalnum() for c in small):
            small = "_" + down
        if any(c.isascii() and c.isalnum() for c in high):
            high = "^" + (up if len(up) == 1 else f"({up})")
        return flat(node[1]) + small + high
    if kind == "frac":
        a, b = flat(node[1]), flat(node[2])
        return "/".join(x if re.fullmatch(r"[\w.]+", x) else f"({x})" for x in (a, b))
    if kind == "grid":
        return "[" + "; ".join(" ".join(flat(c) for c in r) for r in node[1]) + "]"
    if kind == "root":
        inside = flat(node[1])
        return "√" + (inside if re.fullmatch(r"\w+", inside) else f"({inside})")
    return flat(node[1]) if kind == "over" else node[1]


def plain(text):
    """One line of ordinary letters, for buttons and cards: x², √(a+b), 1/2."""
    return "".join(flat(read(piece)) if maths else piece for maths, piece in parts(text)) if has_math(text) else text


SAID = {"+": "plus", "−": "minus", "=": "equals", "×": "times", "·": "times", "÷": "divided by", "±": "plus or minus", "≤": "is at most",
        "≥": "is at least", "≠": "is not", "≈": "is about", "<": "is less than", ">": "is more than", "→": "goes to", "⇒": "so", "∞": "infinity",
        "∫": "the integral of", "∑": "the sum of", "∏": "the product of", "∂": "partial", "°": "degrees", "′": "prime", "⇌": "and back",
        "∈": "in", "∠": "angle", "∝": "is proportional to"}
NAMES = {v: k for k, v in GREEK.items()}


def say(node):
    kind = node[0]
    if kind == "row":
        return " ".join(filter(None, map(say, node[1])))
    if kind == "scripts":
        base, up, down = node[1:]
        out = say(base)
        if base[0] == "big" or base == ("word", "lim"):
            out = out.removesuffix(" of")
            out += (" as " if base[0] == "word" else " from ") + say(down) if down else ""
            return out + (f" to {say(up)}" if up else "") + " of"
        if down:
            out += " " + say(down)
        if up:
            power = flat(up)
            out += {"2": " squared", "3": " cubed", "°": " degrees", "′": " prime"}.get(power, f" to the {say(up)}" + ("," if len(up[1]) > 1 and up[0] == "row" else ""))
        return out
    if kind == "frac":
        a, b = say(node[1]), say(node[2])
        known = {("1", "2"): "one half", ("1", "3"): "one third", ("1", "4"): "one quarter", ("3", "4"): "three quarters", ("2", "3"): "two thirds"}
        return known.get((a, b), f"{a} over {b}")
    if kind == "grid":
        return "the matrix with " + " and ".join("row " + ", ".join(say(c) for c in r) for r in node[1])
    if kind == "root":
        of = flat(node[2]) if node[2] else ""
        return {"": "the square root of ", "3": "the cube root of "}.get(of, f"the {of}th root of ") + say(node[1])
    if kind == "over":
        return say(node[1])
    if kind == "word":
        return {"sin": "sine", "cos": "cosine", "tan": "tangent", "ln": "natural log", "lim": "the limit"}.get(node[1], node[1])
    if node[1] in NAMES:
        return NAMES[node[1]].lower()
    return SAID.get(node[1], "" if node[1] in "()[]{}|" else node[1])


def spoken(text):
    """The maths in a sentence, in words: "x squared plus one half"."""
    if not has_math(text):
        return text
    out = "".join(" " + say(read(piece)) + " " if maths else piece for maths, piece in parts(text))
    return re.sub(r"\s+([.,;:!?])", r"\1", " ".join(out.split())).rstrip(",")
