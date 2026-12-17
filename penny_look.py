# penny_look.py - everything Penny shows: the corner light, Penny herself, the typing box, the question.
import ctypes
import math
import time
from ctypes import wintypes

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QWidget

from penny_character import LEAD, SUN, SUN_LIGHT, Penny
from penny_math import plain
from penny_motion import CREAM, CREAM_SOFT, NIGHT, beat, ease, ease_out, faded, plate
from penny_themes import current_theme, get_theme

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]


class Floating(QWidget):
    """See-through, always on top, and never in the screenshots the model gets."""

    def __init__(self, width, height, flags=Qt.WindowDoesNotAcceptFocus):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(width, height)

    def showEvent(self, _):
        user32.SetWindowDisplayAffinity(int(self.winId()), 0x11)

    def place(self, above):
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.center().x() - self.width() // 2, screen.bottom() - self.height() - above)


BLUE = QColor("#1f7bff")
AMBER = QColor("#ff9d3c")


class Glow(Floating):
    """A blue light in the top-right screen corner while Penny is active. It flares with your voice
    and with its own. Clicks pass through it."""

    SIZE = 250

    def __init__(self, logo):
        super().__init__(self.SIZE, self.SIZE, Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.logo = logo  # its loudness and mode drive the light
        self.on = False
        self.shown = 0.0  # 0 = off, 1 = fully on
        self.flare = self.phase = 0.0
        self.rest_one = False

    def light(self, on):
        self.on = on
        if on and not self.isVisible():
            screen = QApplication.primaryScreen().geometry()
            self.move(screen.right() + 1 - self.SIZE, screen.top())
            self.show()
        if on:
            beat().start(self.tick)

    def tick(self, dt):
        self.shown = min(1.0, self.shown + dt * 3.2) if self.on else max(0.0, self.shown - dt * 2)
        self.phase += dt
        voice = 0.17 + 0.11 * math.sin(self.phase * 3.4) if self.logo.mode == "working" else self.logo.indicator.heat
        self.flare += (voice - self.flare) * (1 - math.exp(-dt * 12))
        if self.shown == 0:
            beat().stop(self.tick)
            self.hide()
            return
        self.rest_one = not self.rest_one  # a soft light needs only half the pictures
        if self.rest_one:
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        voice = self.flare + 0.02 * math.sin(self.phase * 1.7)
        strength = ease(self.shown) * min(1.0, 0.36 + 0.75 * voice)
        pal = self.logo.theme["palette"]
        colour = QColor(pal["glow_ask"]) if self.logo.mode == "asking" else QColor(pal["glow"])
        light = QRadialGradient(QPointF(self.SIZE, 0), self.SIZE * min(1.0, 0.44 + 0.6 * voice))
        for k in range(9):  # an even fall-off, without rings
            at = k / 8
            light.setColorAt(at, faded(colour, (1 - at) ** 2.6 * strength))
        p.fillRect(self.rect(), light)


class Logo(Floating):
    """The active theme's indicator at the bottom of the screen, with small keyboard and pen buttons underneath."""

    W, H = 190, 140
    TIP = QPointF(W / 2 + 22, 94)
    KEYS = QRectF(W / 2 - 31, 117, 27, 18)
    PEN = QRectF(W / 2 + 4, 117, 27, 18)

    def __init__(self, on_keyboard, on_pen, on_click):
        super().__init__(self.W, self.H)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.on_keyboard, self.on_pen, self.on_click = on_keyboard, on_pen, on_click
        self.mode = "listening"  # listening | working | speaking | asking
        self.theme = current_theme()
        self.indicator = self.theme["make_indicator"]()
        self.penny = self.indicator  # compatibility alias
        self.level, self.bands = 0.0, [0.0] * 12
        self.shown = 0.0
        self.leaving = False
        self.over = None  # the button under the mouse
        self.away = lambda: False  # true while she is drawing somewhere else
        self.warm = {"keys": 0.0, "pen": 0.0}  # how far each button has lit up

    def apply_theme(self, theme_id):
        self.theme = get_theme(theme_id)
        self.indicator = self.theme["make_indicator"]()
        self.penny = self.indicator
        self.update()

    def hear(self, level, bands=None):
        """How loud the voice is now, and how that is spread from its lowest to its highest tones."""
        if self.leaving:
            return
        self.level = level
        self.bands = bands if bands and len(bands) == 12 else [level * (0.55 + 0.45 * math.sin(i * 2.4) ** 2) for i in range(12)]

    def appear(self, mode):
        self.mode = mode
        self.leaving = False
        if mode == "working":
            self.level, self.bands = 0.0, [0.0] * 12
        if not self.isVisible():
            self.shown = 0.0
            self.indicator = self.theme["make_indicator"]()
            self.penny = self.indicator
            self.level, self.bands = 0.0, [0.0] * 12
            self.place(2)
            self.show()
            self.raise_()
        beat().start(self.tick)

    def leave(self):
        self.leaving = True
        self.level, self.bands = 0.0, [0.0] * 12

    def tick(self, dt):
        self.indicator.step(dt, self.mode, self.bands, self.level, not self.leaving, self.away())
        self.shown = max(0.0, self.shown - dt * 6) if self.leaving else min(1.0, self.shown + dt * 4)
        for name in self.warm:
            self.warm[name] += ((self.over == name) - self.warm[name]) * (1 - math.exp(-dt * 18))
        if self.leaving and self.shown == 0 and self.indicator.closed():
            beat().stop(self.tick)
            self.hide()
            return
        self.update()

    def button_at(self, e):
        for name, box in (("keys", self.KEYS), ("pen", self.PEN)):
            if box.adjusted(-5, -5, 4, 6).contains(e.position()):
                return name
        return None

    def mouseMoveEvent(self, e):
        self.over = self.button_at(e)

    def leaveEvent(self, _):
        self.over = None

    def mousePressEvent(self, e):
        {"keys": self.on_keyboard, "pen": self.on_pen}.get(self.button_at(e), self.on_click)()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.indicator.paint(p, QRectF(0, 0, self.W, self.H))
        show = ease(self.shown)
        p.translate(0, 5 * (1 - show))
        self.paint_pen(p, self.button(p, self.PEN, self.warm["pen"], show))
        self.paint_keys(p, self.button(p, self.KEYS, self.warm["keys"], show))

    def button(self, p, box, warm, show):
        pal = self.theme["palette"]
        base, hi, fg = QColor(pal["card"]), QColor(pal["accent"]), QColor(pal["accent_fg"])
        p.setOpacity(show * (0.80 + 0.20 * warm))
        p.setPen(QPen(QColor(20, 14, 8, 46), 3))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(box, 6, 6)
        mix = [base.getRgbF()[i] * (1 - warm) + hi.getRgbF()[i] * warm for i in range(3)]
        p.setBrush(QColor.fromRgbF(*mix, 0.94))
        p.setPen(QPen(QColor(255, 253, 248, 62), 1))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(fg if warm > 0.5 else QColor(pal["text"]))
        return box

    def paint_pen(self, p, box):
        pal = self.theme["palette"]
        p.save()
        p.translate(box.center())
        p.rotate(45)
        p.drawRoundedRect(QRectF(-1.6, -6.0, 3.2, 8.2), 0.9, 0.9)
        tip = QPainterPath(QPointF(-1.6, 3.0))
        tip.lineTo(1.6, 3.0)
        tip.lineTo(0, 6.2)
        p.fillPath(tip, QColor(pal["accent_fg"]) if self.warm["pen"] > 0.5 else QColor(pal["accent"]))
        p.restore()

    @staticmethod
    def paint_keys(p, box):
        for row, y in enumerate((5, 8.6)):
            count = 5 - row
            left = box.center().x() - (count * 3.6 - 1.7) / 2
            for i in range(count):
                p.drawRoundedRect(QRectF(left + i * 3.6, box.y() + y, 1.9, 1.9), 0.5, 0.5)
        p.drawRoundedRect(QRectF(box.center().x() - 5, box.y() + 12.3, 10, 1.8), 0.9, 0.9)


class Panel(Floating):
    """A dark panel: the typing box, or a question with Yes and No. It rises into place."""

    def __init__(self, width, height, flags):
        super().__init__(width + 60, height + 64, flags)
        self.card = QRectF(30, 26, width, height)
        self.risen = 0.0

    def rise(self, above):
        self.place(above)
        self.rest_at = self.pos()
        self.risen = 0.0
        self.setWindowOpacity(0.0)
        self.move(self.rest_at.x(), self.rest_at.y() + 14)
        self.show()
        self.raise_()
        beat().start(self.tick)

    def tick(self, dt):
        self.risen = min(1.0, self.risen + dt * 4.5)
        far = ease_out(self.risen)
        self.setWindowOpacity(far)
        self.move(self.rest_at.x(), self.rest_at.y() + round(14 * (1 - far)))
        if self.risen == 1 or not self.isVisible():
            beat().stop(self.tick)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        pal = current_theme()["palette"]
        plate(p, self.card, 18)
        p.setPen(QPen(QColor(pal["border"]), 1.1))
        p.setBrush(QColor(pal["card"]))
        p.drawRoundedRect(self.card, 18, 18)

    def button(self, text, x, y, w, h, colour, hover, command):
        pal = current_theme()["palette"]
        is_primary = colour == "#ffc636"
        bg = pal["accent"] if is_primary else colour
        hov = pal["accent_hover"] if is_primary else hover
        fg = pal["accent_fg"] if is_primary else pal["text"]
        b = QPushButton(text, self)
        b.setGeometry(int(self.card.x() + x), int(self.card.y() + y), w, h)
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.NoFocus)
        b._primary = is_primary
        b.setStyleSheet(f"QPushButton{{background:{bg};color:{fg};border:0;border-radius:11px;"
                        f"font:600 15px 'Segoe UI Variable Text';}}QPushButton:hover{{background:{hov};}}")
        b.clicked.connect(command)
        return b

    def apply_theme(self, theme_id):
        pal = get_theme(theme_id)["palette"]
        for b in self.findChildren(QPushButton):
            if getattr(b, "_primary", False):
                b.setStyleSheet(
                    f"QPushButton{{background:{pal['accent']};color:{pal['accent_fg']};border:0;border-radius:11px;"
                    f"font:600 15px 'Segoe UI Variable Text';}}QPushButton:hover{{background:{pal['accent_hover']};}}"
                )
        self.update()


class Typing(Panel):
    def __init__(self, on_send, on_close):
        super().__init__(600, 64, Qt.Widget)
        self.on_send, self.on_close = on_send, on_close
        self.entry = QLineEdit(self)
        self.entry.setPlaceholderText("Type what you want done")
        self.entry.setFont(QFont("Segoe UI Variable Text", 13))
        self.entry.setGeometry(int(self.card.x()) + 20, int(self.card.y()) + 12, 506, 40)
        self.entry.setStyleSheet("QLineEdit{background:transparent;border:0;color:#faf9f5;"
                                 "selection-background-color:#2f7df6;}")
        self.entry.returnPressed.connect(self.send)
        self.entry.installEventFilter(self)
        arrow = self.button("↑", 544, 12, 42, 40, "#ffc636", "#ffd666", self.send)
        arrow.setStyleSheet(arrow.styleSheet().replace("15px", "21px"))

    def open(self):
        self.entry.clear()
        self.rise(10)
        self.activateWindow()
        self.entry.setFocus()

    def send(self):
        if text := " ".join(self.entry.text().split()):
            self.on_send(text)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.KeyPress and e.key() == Qt.Key_Escape:
            self.on_close()
            return True
        return super().eventFilter(obj, e)


class Question(Panel):
    def __init__(self, on_answer):
        super().__init__(440, 112, Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        for y, h, size, weight, colour in ((14, 24, 12, QFont.DemiBold, "#faf9f5"), (38, 22, 10, QFont.Normal, "#a9b0c0")):
            label = QLabel("Is this okay?", self)
            label.setGeometry(int(self.card.x()) + 20, int(self.card.y()) + y, 400, h)
            label.setFont(QFont("Segoe UI Variable Text", size, weight))
            label.setStyleSheet(f"color:{colour};")
            self.head = self.head if y > 14 else label
        label.setText("Say yes or no, or press a button.")
        self.button("No", 20, 66, 194, 34, "#343744", "#434759", lambda: on_answer(False))
        self.button("Yes", 226, 66, 194, 34, "#ffc636", "#ffd666", lambda: on_answer(True))

    def ask(self, what):
        self.head.setText(self.head.fontMetrics().elidedText(what, Qt.ElideRight, self.head.width()))
        self.rise(132)


class Choices(Panel):
    """A question with answers to press. Right or wrong shows at once."""

    WIDE = 560

    def __init__(self, on_choice):
        super().__init__(self.WIDE, 100, Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.on_choice = on_choice
        self.rows, self.right, self.picked = [], None, None

    def ask(self, question, answers):
        """The right one starts with a star."""
        for w in self.rows:
            w.deleteLater()
        question, answers = plain(question), [plain(a.strip()) for a in answers if a.strip()][:4]
        self.right = next((i for i, a in enumerate(answers) if a.startswith("*")), None)
        self.answers = [a.lstrip("* ") for a in answers]
        self.question, self.picked = question, None
        label = QLabel(question, self)
        label.setWordWrap(True)
        label.setFont(QFont("Segoe UI Variable Text", 13, QFont.DemiBold))
        label.setStyleSheet("color:#fffdf8;")
        label.setFixedWidth(self.WIDE - 44)
        high = max(28, label.heightForWidth(self.WIDE - 44))
        label.move(int(self.card.x()) + 22, int(self.card.y()) + 18)
        label.setFixedHeight(high)
        self.rows = [label]
        y = high + 34
        for i, answer in enumerate(self.answers):
            b = self.button(f"{'ABCD'[i]}   {answer}", 22, y, self.WIDE - 44, 44, "#343744", "#434759", lambda _=False, i=i: self.pick(i))
            b.setStyleSheet(b.styleSheet().replace("font:600 15px", "text-align:left;padding-left:16px;font:600 16px"))
            self.rows.append(b)
            y += 52
        self.card.setHeight(y + 12)
        self.setFixedSize(self.WIDE + 60, int(self.card.height()) + 64)
        for w in self.rows:
            w.show()
        self.rise(138)

    def pick(self, i):
        if self.picked is not None:
            return
        self.picked = i
        for k, b in enumerate(self.rows[1:]):
            colour = "#2f9e62" if k == self.right else "#d9485a" if k == i and self.right is not None else "#3d8bff" if k == i else None
            if colour:
                b.setStyleSheet(b.styleSheet().replace("#343744", colour).replace("#434759", colour))
        QTimer.singleShot(900, self.hide)
        self.on_choice(self.question, self.answers[i], None if self.right is None else i == self.right,
                       None if self.right is None else self.answers[self.right])


class Countdown(Floating):
    """Running timers, small, under the corner light. Clicks pass through it."""

    ROW = 34

    def __init__(self, timers):
        super().__init__(250, 4 * self.ROW + 12, Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.timers = timers  # () -> [{"at", "name", "kind"}]
        self.clock = QTimer(self, interval=250, timeout=self.update)

    def refresh(self):
        # A reminder for this evening need not count down on the screen all day.
        if any(t["at"] - time.time() < 3600 for t in self.timers()):
            screen = QApplication.primaryScreen().geometry()
            self.move(screen.right() - self.width() - 10, screen.top() + 54)
            self.show()
            self.clock.start()
        else:
            self.clock.stop()
            self.hide()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        y = 4
        for t in [t for t in self.timers() if t["at"] - time.time() < 3600][:4]:
            left = max(0, math.ceil(t["at"] - time.time()))
            clock = f"{left // 60}:{left % 60:02d}"
            p.setFont(QFont("Segoe UI Variable Text", 10))
            name = p.fontMetrics().elidedText(t["name"], Qt.ElideRight, 150)
            wide = p.fontMetrics().horizontalAdvance(name) + (8 if name else 0) + 70
            box = QRectF(self.width() - wide - 4, y, wide, self.ROW - 6)
            p.setPen(QPen(faded(SUN, 0.6) if left > 10 else AMBER, 1.2))
            p.setBrush(faded(NIGHT, 0.93))
            p.drawRoundedRect(box, 14, 14)
            p.setPen(CREAM_SOFT)
            p.drawText(box.adjusted(14, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, name)
            p.setFont(QFont("Segoe UI Variable Text", 11, QFont.DemiBold))
            p.setPen(CREAM if left > 10 else QColor("#ffe0a3"))
            p.drawText(box.adjusted(0, 0, -14, 0), Qt.AlignVCenter | Qt.AlignRight, clock)
            y += self.ROW
