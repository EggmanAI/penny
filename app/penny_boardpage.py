# penny_boardpage.py - the Whiteboard page of Penny's window: how the board looks, with a live preview.
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QCheckBox, QColorDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from penny_math import write
from penny_settings import load, save
from penny_surfaces import DEFAULT_COLOUR, DIGITAL, tint
from penny_tools import INKS, LETTERS, SIZES

BOARDS = (("night", "Black"), ("whiteboard", "White"), ("own", "My colour"), ("blackboard", "Chalkboard"), ("notebook", "Notebook"), ("space", "Night sky"))
PAPERS = (("plain", "Plain"), ("dots", "Dots"), ("grid", "Grid"), ("lines", "Lines"))
WRITING = (("small", "Small"), ("normal", "Normal"), ("large", "Large"))
PENS = tuple(zip(("thin", "medium", "thick"), SIZES))
COLOURS = ("#14324a", "#17382e", "#33203f", "#3b1f24", "#2a2d34", "#f6efdf", "#e3eefb", "#e4f4e6", "#fbe7ef")


def world_of(name):
    from penny_stage import WORLDS

    return WORLDS.get(name) or WORLDS["night"]


def chosen():
    """What is set now, with the defaults filled in."""
    cfg = load()
    return {"board": cfg.get("board", "night"), "paper": cfg.get("paper", "plain"), "letters": cfg.get("letters", "normal"),
            "ink": cfg.get("pen_ink", "blue"), "size": cfg.get("pen_size", SIZES[1]), "colour": cfg.get("board_colour", DEFAULT_COLOUR)}


_pictures = {}


def background(name, size, paper):
    """A small picture of a board, as it is on the whole screen."""
    world = world_of(name)
    key = name, getattr(world, "paper", ""), paper, size.width(), size.height()
    if key not in _pictures:
        if len(_pictures) > 40:
            _pictures.clear()
        big = QSize(1280, round(1280 * size.height() / size.width()))
        before = getattr(world, "pattern", None)
        if name in DIGITAL:
            world.pattern = "plain"
        _pictures[key] = world.background(big, 2 * size.width() / 1280)
        if name in DIGITAL:
            world.pattern = before
    return _pictures[key]


class Preview(QWidget):
    """The board with a bit of a lesson on it."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(250)

    def paintEvent(self, _):
        from penny_stage import LOOKS

        now, world = chosen(), world_of(chosen()["board"])
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(box, 12, 12)
        p.save()
        p.setClipPath(clip)
        p.drawImage(box, background(now["board"], self.size(), now["paper"]))
        if now["board"] in DIGITAL:
            world.paint_pattern(p, box, now["paper"], 19)
        font, inks, big = QFont(LOOKS[world.texture]["family"]), {k: QColor(v) for k, v in world.inks.items()}, LETTERS[now["letters"]]
        font.setBold(LOOKS[world.texture].get("bold", False))
        inks.setdefault("pink", QColor("#ff9ccb" if world.dark else "#d6336c"))
        left, y = box.left() + (92 if now["board"] == "notebook" else 40), box.top() + 62

        def line(text, size, ink, gap):
            nonlocal y
            font.setPixelSize(round(size * big))
            words = write(text, font)
            p.fillPath(words.path.translated(left, y), inks[ink])
            y += gap * (0.5 + big / 2)
            return words.wide

        wide = line("Pythagoras", 33, "yellow", 17)
        p.setPen(QPen(inks["yellow"], 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(left - 2, y - 5), QPointF(left + wide + 10, y - 6))
        y += 26 * big
        line("In a right triangle:", 21, "main", 38)
        line("$a^2 + b^2 = c^2$", 24, "green", 38)
        line("$3^2 + 4^2 = 25$,  so  $c = 5$", 21, "main", 0)
        # the triangle
        corner = QPointF(box.left() + box.width() * 0.66, box.top() + box.height() * 0.76)
        shape = QPainterPath(corner)
        shape.lineTo(corner + QPointF(150, 0))
        shape.lineTo(corner + QPointF(0, -112))
        shape.closeSubpath()
        wash = QColor(inks["blue"])
        wash.setAlphaF(0.16)
        p.fillPath(shape, wash)
        p.strokePath(shape, QPen(inks["blue"], 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        font.setPixelSize(20)
        for text, at in (("$a$", (-22, -48)), ("$b$", (68, 27)), ("$c$", (84, -64))):
            p.fillPath(write(text, font).path.translated(corner + QPointF(*at)), inks["orange"])
        # your pen circles the long side
        mine = QPen(inks[now["ink"]], 4.4 * now["size"], Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        loop = QPainterPath(corner + QPointF(70, -84))
        loop.cubicTo(corner + QPointF(122, -100), corner + QPointF(124, -42), corner + QPointF(88, -42))
        loop.cubicTo(corner + QPointF(58, -42), corner + QPointF(56, -84), corner + QPointF(86, -90))
        p.strokePath(loop, mine)
        p.restore()
        p.setPen(QPen(QColor(128, 134, 150, 90), 1))
        p.drawPath(clip)


class Tile(QWidget):
    """Something to pick, shown as it looks."""

    clicked = Signal(str)

    def __init__(self, name, label, high, draw, wide=None):
        super().__init__()
        self.name, self.label, self.draw, self.on, self.over = name, label, draw, False, False
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(label)
        self.setFixedHeight(high + (24 if label else 4))
        self.high = high
        if wide:
            self.setFixedWidth(wide)

    def enterEvent(self, _):
        self.over = True
        self.update()

    def leaveEvent(self, _):
        self.over = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.name)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Space):
            self.clicked.emit(self.name)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p, box = QPainter(self), QRectF(2, 2, self.width() - 4, self.high - 2)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        if not self.isEnabled():
            p.setOpacity(0.35)
        clip = QPainterPath()
        clip.addRoundedRect(box, 9, 9)
        p.save()
        p.setClipPath(clip)
        self.draw(p, box, self)
        p.restore()
        from penny_home import _palette_for

        text = QColor(_palette_for()["text"])
        if self.on or self.over or self.hasFocus():
            p.setPen(QPen(QColor("#ffc636") if self.on else text, 2.4 if self.on else 1.3))
        else:
            p.setPen(QPen(QColor(128, 134, 150, 100), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(box, 9, 9)
        if self.label:
            font = self.font()
            font.setPixelSize(13)
            font.setBold(self.on)
            p.setFont(font)
            p.setPen(text)
            p.drawText(QRectF(0, self.high + 2, self.width(), 20), Qt.AlignCenter, self.label)


class BoardPage:
    """Fills the page. Every choice counts at once, also on a board that is open."""

    def __init__(self, window, lay, card):
        self.window, self.tiles = window, {}
        head, sub = QLabel("Whiteboard"), QLabel("Make the board yours. Every change counts right away, also when the board is open.")
        head.setProperty("role", "h1")
        sub.setProperty("role", "quiet")
        row = QHBoxLayout()
        texts = QVBoxLayout()
        texts.addWidget(head)
        texts.addWidget(sub)
        row.addLayout(texts, 1)
        self.go = QPushButton("Open the board")
        self.go.setProperty("primary", True)
        self.go.setCursor(Qt.PointingHandCursor)
        self.go.clicked.connect(self.open_board)
        row.addWidget(self.go, 0, Qt.AlignVCenter)
        lay.addLayout(row)
        self.preview = Preview()
        lay.addWidget(self.preview)

        frame, box = card()
        box.addWidget(self.title("Board"))
        self.grid(box, "board", BOARDS, 70, self.draw_board, 6)
        self.colour_row = QWidget()
        colours = QHBoxLayout(self.colour_row)
        colours.setContentsMargins(0, 4, 0, 0)
        colours.setSpacing(6)
        for c in COLOURS:
            self.add(colours, "colour", c, "", 34, lambda p, r, t: p.fillRect(r, QColor(t.name)), 38)
        self.pick = QPushButton("Pick any colour…")
        self.pick.setCursor(Qt.PointingHandCursor)
        self.pick.clicked.connect(self.pick_colour)
        colours.addSpacing(6)
        colours.addWidget(self.pick)
        colours.addStretch(1)
        box.addWidget(self.colour_row)
        lay.addWidget(frame)

        frame, box = card()
        self.paper_title = self.title("Paper")
        box.addWidget(self.paper_title)
        self.grid(box, "paper", PAPERS, 46, self.draw_paper, 4)
        box.addSpacing(4)
        box.addWidget(self.title("Size of Penny's writing"))
        self.grid(box, "letters", WRITING, 46, self.draw_letters, 3)
        lay.addWidget(frame)

        frame, box = card()
        box.addWidget(self.title("Your pen"))
        pens = QHBoxLayout()
        pens.setSpacing(6)
        for ink in INKS:
            self.add(pens, "ink", ink, "", 34, self.draw_ink, 38)
        pens.addSpacing(18)
        for name, size in PENS:
            self.add(pens, "size", str(size), "", 34, self.draw_size, 62)
        pens.addStretch(1)
        box.addLayout(pens)
        lay.addWidget(frame)

        frame, box = card()
        self.auto = QCheckBox("Go to the board by herself for a whole topic or unit")
        self.auto.setChecked(bool(load().get("auto_board", True)))
        self.auto.toggled.connect(lambda on: save(auto_board=on))
        box.addWidget(self.auto)
        lay.addWidget(frame)
        self.refresh()

    @staticmethod
    def title(text):
        label = QLabel(text)
        label.setProperty("role", "h2")
        return label

    def add(self, row, group, name, label, high, draw, wide=None):
        tile = Tile(name, label, high, draw, wide)
        tile.clicked.connect(lambda name, group=group: self.choose(group, name))
        self.tiles[group, name] = tile
        row.addWidget(tile)

    def grid(self, box, group, items, high, draw, across):
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, (name, label) in enumerate(items):
            tile = Tile(name, label, high, draw)
            tile.clicked.connect(lambda name, group=group: self.choose(group, name))
            self.tiles[group, name] = tile
            grid.addWidget(tile, i // across, i % across)
        box.addLayout(grid)

    # --------------------------------------------------- what the tiles show
    @staticmethod
    def draw_board(p, box, tile):
        p.drawImage(box, background(tile.name, QSize(130, 78), "plain"))

    @staticmethod
    def flat():
        name = chosen()["board"]
        return world_of(name if name in DIGITAL else "night")

    def draw_paper(self, p, box, tile):
        world = self.flat()
        p.fillRect(box, QColor(world.paper))
        world.paint_pattern(p, box, tile.name, 12)

    def draw_letters(self, p, box, tile):
        world, font = self.flat(), QFont("Segoe Print")
        p.fillRect(box, QColor(world.paper))
        font.setPixelSize({"small": 15, "normal": 20, "large": 27}[tile.name])
        p.setFont(font)
        p.setPen(QColor(world.inks["main"]))
        p.drawText(box, Qt.AlignCenter, "a + b")

    def draw_ink(self, p, box, tile):
        world = self.flat()
        p.fillRect(box, QColor(world.paper))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(world.inks[tile.name]))
        p.drawEllipse(box.center(), 8.5, 8.5)

    def draw_size(self, p, box, tile):
        world, c = self.flat(), box.center()
        p.fillRect(box, QColor(world.paper))
        wave = QPainterPath(c + QPointF(-18, 3))
        wave.cubicTo(c + QPointF(-7, -12), c + QPointF(7, 12), c + QPointF(18, -3))
        p.strokePath(wave, QPen(QColor(world.inks[chosen()["ink"]]), 4.6 * float(tile.name), Qt.SolidLine, Qt.RoundCap))

    # ------------------------------------------------------------- choosing
    def choose(self, group, name):
        if group == "colour":
            self.tell(name)
        elif group == "ink":
            self.tell(f"ink:{name}")
        elif group == "size":
            self.tell(f"size:{name}")
        else:
            self.tell(name)
        self.refresh()

    def pick_colour(self):
        colour = QColorDialog.getColor(QColor(chosen()["colour"]), self.window, "Colour of your board")
        if colour.isValid():
            self.choose("colour", colour.name())

    def tell(self, what):
        """Penny keeps it and shows it at once; without her (the first start) it is only kept."""
        penny = self.window.penny
        if penny is not None and hasattr(penny, "board_style"):
            penny.board_style(what)
            return
        if what.startswith("#"):
            save(board="own", board_colour=what)
            tint(what)
        elif what.startswith("ink:"):
            save(pen_ink=what[4:])
        elif what.startswith("size:"):
            save(pen_size=float(what[5:]))
        else:
            save(**{"board" if what in dict(BOARDS) else "paper" if what in dict(PAPERS) else "letters": what})

    def open_board(self):
        if self.window.penny is not None:
            self.window.hide()
            self.window.penny.enter("board")

    def refresh(self):
        now = chosen()
        tint(now["colour"])
        for (group, name), tile in self.tiles.items():
            tile.on = str(now[group]) == name and (group != "colour" or now["board"] == "own")
            if group == "paper":
                tile.setEnabled(now["board"] in DIGITAL)
            tile.update()
        self.paper_title.setText("Paper" if now["board"] in DIGITAL else "Paper (only for the black, white and coloured board)")
        self.colour_row.setVisible(now["board"] == "own")
        self.preview.update()
