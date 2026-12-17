# penny_stage.py - the place Penny takes you to: a whiteboard, a blackboard or your PDF on a desk, that you both write on.
import copy
import math
import random
import threading
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QApplication

from penny_blackboard import Blackboard
from penny_board import Board, Line
from penny_character import Dust
from penny_desk import Desk
from penny_figure import Figure
from penny_ink import Look, grain_tile, through_grain
from penny_look import user32
from penny_marks import Card, Mark, Words
from penny_motion import beat, clock, ease, ease_out
from penny_surfaces import DIGITAL
from penny_tools import LETTERS, SIZES, Stroke, Tools
from penny_worlds import WORLDS as PAINTED

WORLDS = {**PAINTED, "blackboard": Blackboard(), **DIGITAL}
LOOKS = {"chalk": dict(family="Segoe Print", grain=0.55, shade=0.34, outline=True, tool="chalk"),
         "pencil": dict(family="Ink Free", grain=0.22, shade=0.30, outline=True, bold=True),
         "glow": dict(family="Segoe Print", shade=0.22, outline=True, glow=9.0),
         "marker": dict(family="Segoe Print", shade=0.15, outline=True)}
PINK = {True: "#ff9ccb", False: "#d6336c"}  # a colour of your own, on dark and on light
OPEN_S, LEAVE_S, TURN_S = 1.05, 0.45, 0.34
LIVE_S = 0.033  # the dust moves at 30 pictures a second
BAR = Tools.WIDE + 22  # the strip at the right that is yours


class Page:
    """One page of the board, with everything on it."""

    def __init__(self, world=None, letters="normal"):
        self.marks, self.yours, self.kept, self.steps = [], [], [], []
        self.scroll, self.world, self.letters = 0.0, world, letters
        self.inks = None  # the colours it was written in


class Stage(Board):
    """Unlike the board over your desktop, this one is solid, takes the mouse, never forgets what is on it, and the
    model sees it: what you draw is what it looks at."""

    painted = Signal(object)  # the background is ready
    MOST = 500  # marks on a page

    def __init__(self, on_leave, on_lines):
        super().__init__(Qt.Widget)
        self.on_leave, self.on_lines = on_leave, on_lines
        self.world = None
        self.pictures = {}  # (world, pattern, size) -> its background
        self.picture = None
        self.t, self.way = 0.0, 0  # how far it is open; 1 = opening, -1 = leaving
        self.lived = 0.0
        self.yours = []  # your lines
        self.down = False
        self.sheet = None  # what is finished, as one picture
        self.kept = []  # the marks that are in it
        self.steps = []  # what can be undone: ("add" | "del", things)
        self.last_line = 0.0
        self.grit = Dust()
        self.early = []  # what came while it was still opening
        self.rubbing = None  # the eraser at work: [seconds so far, how long, where, what it takes away]
        self.to_rub = []
        self.out = []  # what your eraser took away in this sweep
        self.books = {}  # "board", or a PDF -> [its pages, the one that is open]
        self.book, self.pages, self.page = "board", [Page()], 0
        self.desk = None  # a PDF lies here
        self.drawer = None  # keeps what is written next to PDFs
        self.scroll = self.goal = 0.0
        self.pull = 0.0  # the wheel goes on past the end of the page
        self.turning = None  # [how far, which way, a picture of the page before]
        self.exact = False  # places are given in pixels of the board itself
        self.tool, self.ink, self.thick = "pen", "blue", SIZES[1]  # yours
        self.letters, self.pattern = "normal", "plain"
        self.thumbs = {}
        self.on_style = lambda name: None  # you chose another look
        self.on_save = lambda: None
        self.on_page = lambda: None  # another page is open
        self.on_unmark = lambda kept: None  # you rubbed out a mark on the words of a PDF
        self.setWindowFlag(Qt.WindowDoesNotAcceptFocus, False)  # Esc and Ctrl+Z are for the board
        self.setAttribute(Qt.WA_ShowWithoutActivating, False)
        self.bar = Tools(self)
        self.bar.hide()
        self.setMouseTracking(True)
        self.painted.connect(self.begin)

    @property
    def on(self):
        return self.world is not None and self.way >= 0

    def showEvent(self, _):
        user32.SetWindowDisplayAffinity(int(self.winId()), 0)

    def cover(self):
        pass

    # ------------------------------------------------------ in and out
    def enter(self, name, document=None, page=0):
        world = WORLDS.get(name) or WORLDS["whiteboard"]
        if document is not None:
            world = WORLDS["whiteboard"]  # print is black on white
        if self.on and document is None and self.desk is None:
            self.change(world)
            return
        if self.on:
            self.put_by()
            self.bar.hide()
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area, scale = screen.geometry(), screen.devicePixelRatio()
        self.world, self.way, self.t, self.early = world, 0, 0.0, []
        self.setFixedSize(area.size())
        self.move(area.topLeft())
        self.desk = Desk(document, area.size(), scale) if document is not None else None
        self.book = self.desk.key if self.desk else "board"
        if self.desk:
            pages = self.books[self.book][0] if self.book in self.books else [None] * document.count
            self.books[self.book] = [pages, max(0, min(page, document.count - 1))]
        self.pages, self.page = self.books.setdefault(self.book, [[Page(world.name, self.letters)], 0])
        self.paint_paper(scale)

    def paint_paper(self, scale=None):
        """The background takes up to a third of a second: not on the thread that draws."""
        world, desk, n, size, scale = self.world, self.desk, self.page, QSize(self.size()), scale or self.devicePixelRatioF()
        key = (desk and (desk.key, n), world.name, getattr(world, "paper", ""), getattr(world, "pattern", ""), size.width(), size.height(), scale)

        def paint():
            if key not in self.pictures:
                picture = desk.background(n, world) if desk else world.background(size, scale)
                self.pictures = {**dict(list(self.pictures.items())[-3:]), key: picture}
            if grain := LOOKS[world.texture].get("grain"):
                grain_tile(grain)
            self.painted.emit(self.pictures[key])

        threading.Thread(target=paint, daemon=True).start()

    def begin(self, picture):
        if self.world is None:
            return
        self.picture = picture
        if self.way != 0:  # it is open: only another paper
            self.update()
            return
        self.way, self.t = 1, 0.0
        self.todo, self.hand, self.to_rub, self.rubbing = [], None, [], None
        self.open_page()
        self.tool = "pen"
        self.cursor_for(None)
        self.bar.settle()
        self.bar.hide()
        self.show()
        self.raise_()
        self.activateWindow()
        user32.SetForegroundWindow(int(self.winId()))
        self.began = time.perf_counter()
        if self.world.name == "blackboard":
            self.on_sound("board_slide", OPEN_S)
        beat().start(self.tick)

    def leave(self):
        if self.world is not None and self.way >= 0:
            self.put_by()
            self.way = -1
            self.t = min(self.t, 1.0)
            self.bar.hide()
            self.bar.styles.hide()
            beat().start(self.tick)

    def gone(self):
        beat().stop(self.tick)
        self.hide()
        self.world, self.way, self.pointer, self.sheet, self.desk, self.turning = None, 0, None, None, None, None
        self.marks, self.yours, self.kept, self.steps = [], [], [], []
        self.todo, self.hand, self.to_rub, self.rubbing, self.down = [], None, [], None, False
        self.scroll = self.goal = 0.0
        self.on_leave()

    # --------------------------------------------------------- its looks
    def make_look(self):
        return Look(self.world.inks, self.world.dark, letters=LETTERS[self.letters], **LOOKS[self.world.texture])

    def ink_of(self, name):
        if self.world is None or name not in self.world.inks:
            return QColor(PINK[bool(self.world and self.world.dark)])
        return QColor(self.world.inks[name])

    @property
    def chalk(self):
        return self.ink_of(self.ink)

    def change(self, world=None, pattern=None, letters=None):
        """Another board, paper or size of writing. Everything on it stays where it is."""
        if pattern:
            self.pattern = pattern
            for each in DIGITAL.values():
                each.pattern = pattern
        self.letters = letters or self.letters
        if self.world is None or self.way <= 0:
            return
        if world is not None and self.desk is None:
            self.world = world
        self.finish_all()
        self.look = self.make_look()
        self.dress(self.pages[self.page], self.marks, self.yours)
        self.sheet = None
        for m in self.kept:
            self.stamp(m)
        self.bar.update()
        self.bar.styles.update()
        self.paint_paper()
        self.update()

    def dress(self, page, marks, yours):
        """Give what is on a page the inks of this board."""
        if page.inks is self.world.inks and (page.world, page.letters) == (self.world.name, self.letters):
            return
        names = {QColor(v).name(): k for k, v in (page.inks or {}).items()}
        page.world, page.letters, page.inks = self.world.name, self.letters, self.world.inks
        for line in yours:
            line.colour = self.ink_of(line.ink)
        for m in marks:
            if getattr(m, "kept_as", None):
                continue
            m.look, size = copy.copy(self.look), m.look.letters  # what is written stays as big as it is
            m.look.letters = size
            if m.kind == "figure":
                m._rebuild(instant=True)
                m.ended = False
                continue
            name = names.get(m.colour.name())
            m.colour = QColor(self.world.inks[name]) if name in self.world.inks else self.look.fit(m.colour)
            if m.card:
                m.card = Card(m, 0, m.screen)
            elif m.words and m.words.box is not None and m.kind != "toast":
                at, title = m.words.box.topLeft(), m.title
                m.text = ("# " if title else "") + m.text
                m.words = Words(m)
                m.words.put(at)

    def thumb(self, name, size):
        key = name, getattr(WORLDS[name], "paper", "")
        if key not in self.thumbs:
            self.thumbs[key] = WORLDS[name].background(QSize(560, 322), 0.5)
        return self.thumbs[key]

    # ------------------------------------------------------------- pages
    def finish_all(self):
        """Whatever was still being drawn is simply there."""
        self.finish_rubbing()
        for m in self.marks:
            if m.kind == "figure":
                for sketch in [m.now, *m.todo]:
                    if sketch is not None:
                        m.keep(sketch)
                m.now, m.todo, m.ended = None, [], False
            elif m.kind != "toast" and m.gone is None:
                m.begun = min(m.begun or 1e18, clock() - 1000)
        self.todo, self.hand = [], None
        for m in self.marks:
            if m.kind not in ("figure", "toast") and m not in self.kept:
                self.kept.append(m)
                self.stamp(m)

    def put_by(self):
        """Close this page: it is kept as it is."""
        if self.world is None or self.t < 1 or self.way <= 0:
            return
        self.finish_all()
        page = self.pages[self.page]
        page.marks, page.yours, page.kept, page.steps = [m for m in self.marks if m.kind != "toast"], self.yours, self.kept, self.steps
        page.scroll = self.scroll
        self.books[self.book] = [self.pages, self.page]
        self.store()

    def store(self):
        if self.desk and self.drawer:
            self.drawer.keep(self.desk, self.page, self.yours, self.marks)
            self.drawer.save()

    def open_page(self):
        self.look = self.make_look()
        page = self.pages[self.page]
        if page is None:
            page = self.pages[self.page] = Page(self.world.name, self.letters)
            if self.desk and self.drawer:
                page.yours, events = self.drawer.of(self.desk, self.page)
                for line in page.yours:
                    line.colour = self.ink_of(line.ink)
                page.marks = [self.remake(event) for event in events]
                page.kept = page.yours + [m for m in page.marks if m.kind != "figure"]
        self.dress(page, page.marks, page.yours)
        self.marks, self.yours, self.kept, self.steps = list(page.marks), page.yours, page.kept, page.steps
        self.scroll = self.goal = page.scroll
        self.sheet, self.active_figure = None, None
        for m in self.kept:
            self.stamp(m)
        self.on_page()
        self.bar.update()
        self.update()

    def remake(self, event):
        """Something that was kept, as it was."""
        self.exact = True
        try:
            if event["kind"] == "figure":
                figure = Figure(event, self)
                figure.svg_lines = list(event.get("svg", []))
                figure._rebuild(instant=True)
                figure.ended = False
                return figure
            mark = Mark(event["kind"], event, self)
            mark.begun = clock() - 1000
            return mark
        finally:
            self.exact = False

    def go_page(self, n, top=True):
        """Turn to another page."""
        if self.world is None or self.way <= 0 or self.t < 1 or not 0 <= n < len(self.pages) or n == self.page:
            return False
        before, way = self.snapshot(), 1 if n > self.page else -1
        self.put_by()
        self.page = n
        self.books[self.book] = [self.pages, n]
        if self.desk:
            self.picture = self.desk.background(n, self.world)
        self.open_page()
        if self.desk:
            self.scroll = self.goal = 0.0 if top else self.lowest()
        self.turning = [0.0, way, before]
        return True

    def new_page(self):
        """An empty page, behind the last one."""
        if self.desk or self.world is None or not (self.marks or self.yours) and self.page == len(self.pages) - 1:
            return
        last = self.pages[-1]
        if self.page == len(self.pages) - 1 or last.marks or last.yours:
            self.pages.append(Page(self.world.name, self.letters))
        self.go_page(len(self.pages) - 1)

    def snapshot(self, whole=False):
        """What is to be seen now, without the tools; or the whole page."""
        k, by = self.devicePixelRatioF(), 0 if whole else self.scroll
        size = self.canvas().size().toSize() if whole else self.size()
        image = QImage(size * k, QImage.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(k)
        p = QPainter(image)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        p.translate(0, -by)
        p.drawImage(QPointF(0, 0), self.picture)
        self.paint_content(p)
        p.end()
        return image

    def paint_content(self, p):
        self.paint_print_marks(p)
        for m in self.marks:
            if m.kind == "figure":
                self.paint_mark(p, m)
        if self.sheet is not None:
            p.drawImage(QPointF(0, 0), self.sheet)

    def pictures_of_all(self):
        """Every page with something on it (of a PDF: every page), for saving."""
        here, scroll = self.page, self.scroll
        self.put_by()
        for n in range(len(self.pages)):
            page = self.pages[n]
            if not self.desk and not (page.marks or page.yours):
                continue
            self.page = n
            if self.desk:
                self.picture = self.desk.background(n, self.world)
            self.open_page()
            self.finish_all()
            yield self.snapshot(whole=True)
            page = self.pages[n]
            page.marks, page.yours, page.kept = self.marks, self.yours, self.kept
        self.page = here
        if self.desk:
            self.picture = self.desk.background(here, self.world)
        self.open_page()
        self.scroll = self.goal = scroll

    # ------------------------------------------------- marks on a PDF
    def lay(self, items, fresh=()):
        """`items`: kept mark -> what to draw for it. `fresh` ones are drawn by hand, the others are simply there."""
        self.take_out([m for m in self.marks if getattr(m, "kept_as", None) and m.kept_as not in items])
        have = {m.kept_as for m in self.marks if getattr(m, "kept_as", None)}
        for key, events in items.items():
            if key in have:
                continue
            for event in events:
                self.exact = True
                mark = Mark(event["kind"], event, self)
                mark.kept_as = key
                if key in fresh and self.t >= 1:
                    self.add(mark)
                else:
                    mark.begun = clock() - 1000
                    self.marks.append(mark)
                    self.kept.append(mark)
                    self.stamp(mark)
                self.exact = False
        self.wake()
        self.update()

    # ------------------------------------------------------------ places
    def canvas(self):
        """The whole page, also what is scrolled away."""
        return QRectF(0, 0, self.width(), self.desk.deep(self.page) if self.desk else self.height())

    def lowest(self):
        return max(0.0, self.canvas().height() - self.height())

    def scroll_to(self, y):
        self.goal = max(0.0, min(self.lowest(), y))

    def offset(self):
        x = self.width() * (1 - ease_out(self.turning[0])) * self.turning[1] if self.turning else 0.0
        return QPointF(round(x), -round(self.scroll))

    def update(self, *what):
        if what and self.turning is None:
            super().update(QRegion(what[0]).translated(0, -round(self.scroll)))
        else:
            super().update()

    def here(self, x, y):
        return QPointF(x, y) if self.exact else super().here(x, y) + QPointF(0, round(self.scroll))

    def area(self):
        """Where there is room to write, of what can be seen."""
        if self.world is None:
            return QRectF(self.rect())
        box = QRectF(24, 20, self.width() - 48, self.height() - 40) if self.desk else self.world.safe_area(self.size())
        box.setRight(min(box.right(), self.width() - BAR))
        return box.translated(0, round(self.scroll))

    def screen_at(self, point):
        return self.canvas() if self.exact else self.area()

    def main_screen(self, free=False):
        return QRectF(self.rect()).translated(0, round(self.scroll))

    # ------------------------------------------------------------- time
    def tick(self, dt):
        if user32.GetAsyncKeyState(0x1B) & 0x8000 and self.way > 0 and self.t >= 1 and (
                self.isActiveWindow() or self.geometry().contains(QCursor.pos())):
            self.leave()
        if self.way and (self.t < 1 or self.way < 0):
            self.t += dt / (getattr(self.world, "open_s", OPEN_S) if self.way > 0 else -LEAVE_S)
            if self.t <= 0:
                self.gone()
                return
            self.t = min(1.0, self.t)
            self.update()
            if self.t < 1 or self.way < 0:
                return
            self.bar.show()
            self.bar.raise_()
            early, self.early = self.early, []
            for event in early:
                self.show_event(event)
        if self.turning:
            self.turning[0] += dt / TURN_S
            if self.turning[0] >= 1:
                self.turning = None
            self.update()
        if self.scroll != self.goal:
            far = self.goal - self.scroll
            self.scroll = self.goal if abs(far) < 0.5 else self.scroll + far * (1 - math.exp(-dt * 16))
            self.update()
        self.lived += dt
        before = self.grit.bounds()
        super().tick(dt)
        self.shed(dt)
        self.rub(dt)
        self.grit.step(dt)
        for box in (before, self.grit.bounds()):
            if not box.isEmpty():
                self.update(box.toAlignedRect())
        for m in [m for m in self.marks if m.kind not in ("figure", "toast") and m not in self.kept and not m.moving()]:
            self.kept.append(m)
            self.stamp(m)
        if self.lived >= LIVE_S and self.world is not None:
            self.lived = 0.0
            spots = self.world.live_areas(self.size(), time.perf_counter() - self.began)
            self.dust, old = spots, getattr(self, "dust", [])
            for box in old + spots:
                super().update(QRegion(box.toAlignedRect()))

    def shed(self, dt):
        """Chalk crumbles where it writes."""
        if self.pointer is not None:
            self.pointer.home = self.look.tool
        if self.pointer is None or self.pointer.tool != "chalk" or self.pointer.pen < 0.5:
            return
        if random.random() < dt * (14 + min(60, math.hypot(self.pointer.vx, self.pointer.vy) * 0.05)):
            self.grit.puff(self.pointer.at(), self.pointer.colour or QColor("#ffffff"), 1, 2.0, 20)

    # ------------------------------------------------------- her eraser
    def rub(self, dt):
        """She rubs things out by hand: to and fro over them, and behind the eraser they are gone."""
        if self.rubbing is None:
            if not self.to_rub or self.hand is not None:
                return
            box, marks = self.to_rub.pop(0)
            lasts = min(1.15, 0.30 + box.width() / 1500 + box.height() / 1400) / (1 + 0.5 * len(self.to_rub))
            ghost = self.blank()  # from now on these are only a picture that is being rubbed away
            for m in marks:
                self.stamp(m, ghost)
            self.take_out(marks)
            self.rubbing = [-0.22, lasts, box, ghost]
            self.fly(self.rub_at(0), 2.0)
            self.pointer.take("eraser")
            self.on_sound("eraser", lasts)
        self.rubbing[0] += dt
        so_far, lasts, box, _ = self.rubbing
        self.pointer.until = clock() + 0.6
        if so_far < 0:
            self.pointer.goal, self.pointer.quick = self.rub_at(0), 26.0
            return
        t = min(1.0, so_far / lasts)
        self.pointer.put(self.rub_at(t), dt)
        self.pointer.pen = 1.0
        self.pointer.rub += dt * 24
        if self.look.tool == "chalk" and random.random() < dt * 60:
            self.grit.puff(self.pointer.at() + QPointF(0, 4), QColor("#e9eee6"), 2, 26, 34)
        self.update(box.toAlignedRect().adjusted(-40, -50, 40, 40))
        if t >= 1:
            self.rubbing = None
            self.pointer.goal = self.pointer.at() + QPointF(30, 24)
            self.pointer.take(self.look.tool)

    def rub_at(self, t):
        """To and fro, a little further down each time."""
        box = self.rubbing[2]
        rows = max(1, min(5, round(box.height() / 70)))
        row = min(rows - 1, int(t * rows))
        along = ease(t * rows - row)
        x = box.left() + box.width() * (along if row % 2 == 0 else 1 - along)
        return QPointF(x, box.top() + box.height() * (row + 0.5) / rows + 14)

    def rubbed(self):
        """The part that is already clean."""
        so_far, lasts, box, _ = self.rubbing
        out, t = QRegion(), max(0.0, min(1.0, so_far / lasts))
        rows = max(1, min(5, round(box.height() / 70)))
        row, high = min(rows - 1, int(t * rows)), box.height() / rows
        if so_far <= 0:
            return out
        if row:
            out = out.united(QRectF(box.left(), box.top(), box.width(), high * row).toAlignedRect())
        along = ease(t * rows - row)
        x = box.left() + (0 if row % 2 == 0 else box.width() * (1 - along))
        return out.united(QRectF(x, box.top() + high * row, box.width() * along, high + 1).toAlignedRect())

    def asleep(self):
        return False  # it stays until you leave

    # -------------------------------------------------------- what is on it
    def show_event(self, event):
        if event["kind"] in ("act", "click"):
            return
        if self.t < 1 or self.way <= 0:
            self.early.append(event)
            return
        super().show_event({**event, "stay": 1e9} if event["kind"] != "toast" else event)

    def hug(self, mark):
        """A highlighter goes over the words that are there, however roughly the place was given."""
        under = [m.words for m in self.marks if m.words and m.words.box is not None and m.kind in ("text", "label", "step")
                 and mark.rect.intersects(m.words.box)
                 and (r := mark.rect.intersected(m.words.box)).width() * r.height() > 0.35 * m.words.box.width() * m.words.box.height()]
        if not under:
            return
        box = under[0].box
        for words in under[1:]:
            box = box.united(words.box)
        wide = box.adjusted(-6, 2, 8, -2)
        left, right = max(wide.left(), mark.rect.left() - 12), min(wide.right(), max(mark.rect.right() + 12, wide.left() + 40))
        mark.rect = QRectF(left, wide.top(), right - left, wide.height())
        mark.rows = sum(len(words.rows) for words in under)
        mark.draw_again()

    def add(self, mark):
        if self.exact:  # on the words of a PDF: the place is right already
            super().add(mark)
            return
        if mark.kind == "highlight" and mark.rect is not None:
            self.hug(mark)
        if mark.kind in ("answer", "card") and mark.at is None:
            mark.at = self.area().topLeft()
        if mark.kind in ("text", "label") and mark.words and mark.words.box is not None and not mark.strokes:
            self.fold(mark)
            self.make_room(mark)
        super().add(mark)
        if mark.title:  # a title gets its line
            box, name, self.exact = mark.words.box, mark.colour.name(), True
            y = box.bottom() - 3
            line = Mark("line", {"points": [[box.left() - 4, y + 2], [box.right() + 14, y]], "color": name, "stay": 1e9}, self)
            self.exact = False
            line.colour = QColor(self.world.inks["yellow"]) if name == QColor(self.world.inks["main"]).name() else line.colour
            self.todo.append(line)
            self.marks.append(line)

    def fold(self, mark):
        """A line that is too long for the board goes on under itself."""
        from penny_sheet import wrapped

        area = self.area()
        left = max(mark.at.x(), area.left() + 10)
        beside = self.desk is not None and left > self.desk.sheet(self.page).right() - 60
        if beside:
            left = max(left, self.desk.sheet(self.page).right() + 18)
        room, high = area.right() - 14 - left, mark.words.box
        for m in self.marks:  # it ends where a picture begins
            if m.kind == "figure" and m.gone is None and m.covered.left() > left + 220 and m.covered.top() < high.bottom() - 12 and m.covered.bottom() > high.top() + 12:
                room = min(room, max(260.0, m.covered.left() - left - 10))
        here = room > 260 or beside and room > 90
        wide = room if here else area.width() - 30
        if mark.words.size.x() > wide + 8:
            lines, *_ = wrapped(mark.text, 0, wide, mark.words.font)
            mark.text = ("# " if mark.title else "") + "\n".join(lines)
            mark.words = Words(mark)
            if mark.words.size.x() > wide + 8:  # one long formula: it cannot be broken, but it can be smaller
                mark.text = ("# " if mark.title else "") + mark.text
                mark.look = copy.copy(mark.look)
                mark.look.letters *= max(0.3, wide / mark.words.size.x())
                mark.words = Words(mark)
        mark.words.put(QPointF(left if here else area.left() + 14, mark.at.y()))

    def make_room(self, mark):
        """Nothing is written over something else: it moves down until there is room."""
        def ink(words):
            air = words.line.lineSpacing() * 0.20
            return words.box.adjusted(2, air, -2, -air)

        going = [m for _, marks in self.to_rub for m in marks]
        others = [ink(m.words) for m in self.marks if m.kind in ("text", "label") and m.words and m.words.box is not None
                  and m.gone is None and (not mark.id or m.id != mark.id) and m not in going]
        start, floor = QPointF(mark.words.box.topLeft()), self.area().bottom()
        for _ in range(16):
            mine = ink(mark.words)
            hit = next((o for o in others if o.intersected(mine).height() > 5 and o.intersected(mine).width() > 8), None)
            if hit is None:
                return
            mark.words.box.moveTop(mark.words.box.top() + hit.bottom() - mine.top() + 3)
            if mark.words.box.bottom() > floor + 4:
                break
        mark.words.box.moveTopLeft(start)  # no room below: where she wanted it

    def drop_all(self, kind):
        if kind != "figure":  # pictures stay next to each other until they are wiped
            super().drop_all(kind)

    def drop(self, mark):
        """Out with the eraser, unless it was not drawn yet or is only a note."""
        self.todo = [m for m in self.todo if m is not mark]
        if self.hand is mark:
            self.hand = None
        if mark.kind == "toast" or not mark.there():
            self.take_out([mark])
        elif not any(mark in marks for _, marks in self.to_rub):
            self.rub_out([mark])

    def erase(self, event):
        """One thing by its name, or what lies in a place: hers and yours alike."""
        if "rect" not in event:
            super().erase(event)
            return
        x, y, w, h = event["rect"]
        spot = QRectF(self.here(x, y), self.here(x + w, y + h))

        def inside(box):
            part = box.intersected(spot)
            return part.width() * part.height() > 0.5 * max(1.0, box.width() * box.height())

        going = [m for _, marks in self.to_rub for m in marks]
        if hit := [m for m in [*self.marks, *self.yours] if m not in going and m.kind != "toast" and m.there() and inside(self.extent(m))]:
            self.rub_out(hit)

    def extent(self, m):
        return self.box_of(m) if isinstance(m, Line) else m.covered if m.kind == "figure" else m.bounds().adjusted(14, 14, -14, -14)

    def rub_out(self, things):
        box = QRectF()
        for m in things:
            box = box.united(self.extent(m))
        self.todo = [m for m in self.todo if m not in things]
        if self.hand in things:
            self.hand = None
        self.steps.append(("del", list(things)))
        self.to_rub.append((box.intersected(self.canvas()), list(things)))

    def wipe(self):
        """The whole page, in broad sweeps."""
        self.finish_rubbing()
        self.marks = [m for m in self.marks if m.kind != "toast" and m.there()]
        self.todo, self.hand, self.active_figure = [], None, None
        for m in self.marks:
            if m.kind == "figure":  # what was not drawn yet is not drawn any more
                m.todo = []
        for key in {m.kept_as for m in self.marks if getattr(m, "kept_as", None)}:
            self.on_unmark(key)
        if (things := [*self.marks, *self.yours]) and self.t >= 1:
            self.rub_out(things)

    def finish_rubbing(self):
        self.rubbing, waiting, self.to_rub = None, self.to_rub, []
        for _, marks in waiting:
            self.take_out(marks)

    def take_out(self, things):
        """Off the board, at once. Only that part of the picture is made again."""
        if not things:
            return
        self.marks = [m for m in self.marks if m not in things]
        self.yours = [m for m in self.yours if m not in things]
        self.todo = [m for m in self.todo if m not in things]
        was = [m for m in things if m in self.kept]
        if was:
            self.kept = [m for m in self.kept if m not in was]
            region = QRegion()
            for m in was:
                region = region.united(self.reach(m))
            if self.sheet is not None:
                p = QPainter(self.sheet)
                p.setClipRegion(region)
                p.setCompositionMode(QPainter.CompositionMode_Clear)
                p.fillRect(region.boundingRect(), Qt.transparent)
                p.end()
                for m in self.kept:
                    if region.intersects(self.reach(m)):
                        self.stamp(m, clip=region)
        self.update()

    def reach(self, m):
        return (self.box_of(m) if isinstance(m, Line) else m.bounds()).toAlignedRect().adjusted(-2, -2, 2, 2)

    def bring_back(self, things):
        for m in things:
            if isinstance(m, Line):
                self.yours.append(m)
            else:
                m.gone = None
                self.marks.append(m)
                if m.kind == "figure":
                    m.touched = clock()
                    continue
            self.kept.append(m)
            self.stamp(m)
        self.update()

    def undo(self):
        """The last thing you did, or that was rubbed out."""
        self.finish_rubbing()
        if not self.steps:
            return
        how, things = self.steps.pop()
        if how == "add":
            self.take_out(things)
        else:
            self.bring_back([m for m in things if m not in self.marks and m not in self.yours])
        self.store()

    def blank(self):
        k = self.devicePixelRatioF()
        sheet = QImage(self.canvas().size().toSize() * k, QImage.Format_ARGB32_Premultiplied)
        sheet.setDevicePixelRatio(k)
        sheet.fill(0)
        return sheet

    def stamp(self, mark, onto=None, clip=None):
        """It will not change any more: keep it as a picture."""
        if onto is None and self.over_print(mark):
            return
        if onto is None:
            onto = self.sheet = self.sheet or self.blank()
        p = QPainter(onto)
        if clip is not None:
            p.setClipRegion(clip)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        if isinstance(mark, Line):
            if mark.tool == "marker":  # a highlighter goes under the words, so they stay sharp
                p.setCompositionMode(QPainter.CompositionMode_DestinationOver)
            stroke_by_hand(p, self.box_of(mark), self.look, mark)
        else:
            if mark.kind in ("highlight", "marker") and not getattr(mark, "kept_as", None):
                p.setCompositionMode(QPainter.CompositionMode_DestinationOver)
                picture = QImage(onto.size(), QImage.Format_ARGB32_Premultiplied)
                picture.setDevicePixelRatio(onto.devicePixelRatio())
                picture.fill(0)
                q = QPainter(picture)
                q.setRenderHints(QPainter.Antialiasing)
                self.paint_by_hand(q, mark)
                q.end()
                p.drawImage(QPointF(0, 0), picture)
            else:
                self.paint_by_hand(p, mark)
        p.end()

    @staticmethod
    def box_of(line):
        xs, ys = [q.x() for q in line.points + [line.raw]], [q.y() for q in line.points + [line.raw]]
        return QRectF(min(xs) - line.edge, min(ys) - line.edge, max(xs) - min(xs) + 2 * line.edge, max(ys) - min(ys) + 2 * line.edge)

    def your_lines(self, shown=1280):
        """Where you drew, in the pixels of the picture the model gets."""
        k = min(1.0, shown / max(self.width(), self.height()))
        seen = [b.translated(0, -self.scroll) for b in map(self.box_of, self.yours)]
        return [[round(v * k) for v in (b.x(), b.y(), b.width(), b.height())] for b in seen if b.bottom() > 0 and b.top() < self.height()]

    def notes(self, shown=1280):
        """What the model should know about the board."""
        k, a = min(1.0, shown / max(self.width(), self.height())), self.area().translated(0, -round(self.scroll))
        down = f"y {a.top() * k:.0f}-{a.bottom() * k:.0f}"
        high = f"Writing is {30 * LETTERS[self.letters] * k:.0f} high."
        if self.desk:
            paper = self.desk.sheet(self.page)
            out = [f"You are both at the desk already, so stay here. Their page lies at x {paper.left() * k:.0f}-{paper.right() * k:.0f}. The free board next to it "
                   f"is x {(paper.right() + 24) * k:.0f}-{a.right() * k:.0f}, {down}: your text, figures and worked solutions go there. {high}"]
        else:
            pages = f" This is page {self.page + 1} of {len(self.pages)}." if len(self.pages) > 1 else ""
            out = [f"You are both at the {getattr(self.world, 'title', self.world.name).lower()} already, so stay here. The whole picture is your board: teach and draw "
                   f"on it right away. Write inside x {a.left() * k:.0f}-{a.right() * k:.0f}, {down}. {high}{pages}"]
        if figs := self.figure_notes(shown=shown, max_chars=700):
            out.append("Drawings on board (edit with figure @id add|fix|move|resize|scale|redraw): " + figs)
        going, things = [m for _, marks in self.to_rub for m in marks], []
        for m in self.marks:
            if m.kind == "toast" or m in going or getattr(m, "kept_as", None) or not m.there():
                continue
            b = self.extent(m).translated(0, -self.scroll)
            if b.bottom() > 0 and b.top() < self.height():
                words = "" if m.kind == "figure" else (m.text or "").strip().replace("\n", " ")[:48]
                things.append(" ".join(str(round(v * k)) for v in (b.x(), b.y(), b.width(), b.height())) + (f' "{words}"' if words else ""))
        if things:
            out.append("Already on it (x y w h): " + "; ".join(things[-30:]))
        if lines := self.your_lines(shown):
            out.append("The user drew these lines with their own pen (x y w h, newest last): " + "; ".join(" ".join(map(str, b)) for b in lines[-40:]))
        return out

    # ------------------------------------------------------------ painting
    def paintEvent(self, e):
        if self.picture is None or self.world is None:
            return
        p = QPainter(self)
        if self.t < 1:
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            self.world.paint_entrance(p, self.size(), self.picture, self.t if self.way > 0 else ease(self.t))
            return
        k, by = self.picture.devicePixelRatio(), self.offset()
        if self.turning:
            before = QPointF(by.x() - self.width() * self.turning[1], 0)
            if self.desk is None:
                p.drawImage(QPointF(0, 0), self.picture)
            p.drawImage(before, self.turning[2])
            p.drawImage(QPointF(by.x(), by.y()), self.picture)
        else:
            for box in e.region():
                p.drawImage(QRectF(box), self.picture, QRectF(box.x() * k, (box.y() - by.y()) * k, box.width() * k, box.height() * k))
        self.world.paint_live(p, self.size(), time.perf_counter() - self.began)
        p.end()
        super().paintEvent(e)
        if self.down and self.yours and self.yours[-1] not in self.kept:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.translate(by)
            line = self.yours[-1]
            through_grain(p, self.box_of(line), self.look, lambda q: line.paint(q, line.colour))
            p.end()

    def over_print(self, m):
        """A highlighter on paper that is printed already: the print stays as dark as it was."""
        return self.desk is not None and (m.kind in ("highlight", "marker") or isinstance(m, Stroke) and m.tool == "marker")

    def paint_print_marks(self, p, region=None):
        if self.desk is None:
            return
        p.setCompositionMode(QPainter.CompositionMode_Multiply)
        for m in [*self.marks, *self.yours]:
            if self.over_print(m) and m in self.kept and (region is None or region.intersects(self.reach(m))):
                p.setOpacity(1.0)
                m.paint(p, m.colour) if isinstance(m, Line) else m.paint(p)
        p.setOpacity(1.0)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)

    def paint_under(self, p, region):
        """What is written, less what the eraser has been over."""
        self.paint_print_marks(p, region)
        for sheet, clean in ((self.sheet, None), (self.rubbing and self.rubbing[3], self.rubbed if self.rubbing else None)):
            if sheet is not None:
                k = sheet.devicePixelRatio()
                for box in region.subtracted(clean()) if clean else region:
                    p.drawImage(QRectF(box), sheet, QRectF(box.x() * k, box.y() * k, box.width() * k, box.height() * k))

    def paint_over(self, p, region):
        self.grit.paint(p)

    def paint_mark(self, p, mark):
        if mark not in self.kept:
            self.paint_by_hand(p, mark)

    def paint_by_hand(self, p, mark):
        if mark.kind in ("figure", "toast") or getattr(mark, "kept_as", None):
            mark.paint(p)
        else:
            through_grain(p, mark.bounds(), self.look, mark.paint)

    # ---------------------------------------------------- mouse and keys
    def tool_at(self, at):
        """The chalks and the eraser on the ledge of the blackboard."""
        return self.world.tool_at(self.size(), at) if hasattr(self.world, "tool_at") and not self.desk else None

    def cursor_for(self, at):
        if at is not None and self.tool_at(at):
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.setCursor(ring() if self.tool == "eraser" else Qt.CrossCursor)

    def mousePressEvent(self, e):
        if self.t < 1 or self.way <= 0:
            return
        self.bar.styles.hide()
        tool, at = self.tool_at(e.position()), e.position() - QPointF(0, self.offset().y())
        if e.button() == Qt.RightButton:
            self.undo()
        elif e.button() != Qt.LeftButton:
            return
        elif tool:
            self.tool, self.ink = ("eraser", self.ink) if tool == "eraser" else ("pen", tool)
            self.bar.update()
        elif self.tool == "eraser":
            self.down, self.out = True, []
            self.sweep(at)
        else:
            line = Stroke(at, self.tool, self.thick, self.ink)
            line.colour = QColor(self.chalk)
            self.down = True
            self.yours.append(line)

    def sweep(self, at):
        """Your eraser: a line or a word goes as soon as you touch it."""
        def close(m):
            return any(math.hypot(q.x() - at.x(), q.y() - at.y()) < 13 + m.width / 2 for points, _ in m.strokes for q in points)

        hit, spot = [line for line in self.yours if line.near(at, 13)], QRectF(at.x() - 9, at.y() - 9, 18, 18)
        going = [m for _, marks in self.to_rub for m in marks]
        for m in self.marks:
            if m.kind == "toast" or not m.there() or m in self.todo or m is self.hand or m in going:
                continue
            on_words = bool(m.words and m.words.box is not None and m.words.box.adjusted(4, 10, -4, -10).intersects(spot))
            if m.covered.adjusted(10, 10, -10, -10).intersects(spot) if m.kind == "figure" else m.card.box.intersects(spot) if m.card else on_words or close(m):
                hit.append(m)
        if not hit:
            return
        for key in {m.kept_as for m in hit if getattr(m, "kept_as", None)}:
            hit += [m for m in self.marks if getattr(m, "kept_as", None) == key and m not in hit]
            self.on_unmark(key)
        self.out += hit
        self.take_out(hit)

    def mouseMoveEvent(self, e):
        if self.world is None:
            return
        if not self.down:
            self.cursor_for(e.position())
            return
        at = e.position() - QPointF(0, self.offset().y())
        if self.tool == "eraser":
            self.sweep(at)
            return
        line = self.yours[-1]
        near = line.points[-4:]
        line.add(at)
        near += [at, line.points[-1]]
        if line.tool == "marker":  # see-through: it is painted as a whole
            self.update(self.box_of(line).toAlignedRect().adjusted(-4, -4, 4, 4))
            return
        xs, ys, edge = [q.x() for q in near], [q.y() for q in near], line.edge + 4
        self.update(QRectF(min(xs) - edge, min(ys) - edge, max(xs) - min(xs) + 2 * edge, max(ys) - min(ys) + 2 * edge).toAlignedRect())

    def mouseReleaseEvent(self, _):
        if not self.down:
            return
        self.down = False
        if self.tool == "eraser":
            if mine := [m for m in self.out if not getattr(m, "kept_as", None)]:
                self.steps.append(("del", mine))
            self.store()
            return
        line = self.yours[-1]
        line.end()
        self.last_line = time.monotonic()
        self.kept.append(line)
        self.steps.append(("add", [line]))
        self.stamp(line)
        self.update(self.box_of(line).toAlignedRect())
        self.store()
        self.on_lines()

    def wheelEvent(self, e):
        by = e.angleDelta().y()
        if not self.desk or self.way <= 0 or not by:
            return
        before = self.goal
        self.scroll_to(self.goal - by * 0.9)
        if self.goal != before:
            self.pull = 0.0
            return
        self.pull = self.pull + by if self.pull * by > 0 else by
        if abs(self.pull) >= 360:  # three more turns of the wheel at the end: the next page
            self.go_page(self.page + (1 if self.pull < 0 else -1), top=self.pull < 0)
            self.pull = 0.0

    def keyPressEvent(self, e):
        if self.t < 1 or self.way <= 0:
            return
        if e.key() == Qt.Key_Escape:
            self.leave()
        elif e.key() == Qt.Key_Z and e.modifiers() & Qt.ControlModifier:
            self.undo()
        elif e.key() in (Qt.Key_PageDown, Qt.Key_Right):
            self.go_page(self.page + 1)
        elif e.key() in (Qt.Key_PageUp, Qt.Key_Left):
            self.go_page(self.page - 1)
        elif e.key() in (Qt.Key_Down, Qt.Key_Up) and self.desk:
            self.scroll_to(self.goal + (120 if e.key() == Qt.Key_Down else -120))


def stroke_by_hand(p, box, look, line):
    """Your line as one picture, so that it can also go under what is there."""
    if line.tool != "marker":
        through_grain(p, box, look, lambda q: line.paint(q, line.colour))
        return
    k, box = p.device().devicePixelRatioF(), QRectF(box.toAlignedRect())
    piece = QImage(max(1, int(box.width() * k)), max(1, int(box.height() * k)), QImage.Format_ARGB32_Premultiplied)
    piece.setDevicePixelRatio(k)
    piece.fill(0)
    q = QPainter(piece)
    q.setRenderHint(QPainter.Antialiasing)
    q.translate(-box.topLeft())
    line.paint(q, line.colour)
    q.end()
    p.drawImage(box.topLeft(), piece)


_ring = []


def ring():
    """The cursor of your eraser."""
    if not _ring:
        picture = QPixmap(30, 30)
        picture.fill(Qt.transparent)
        p = QPainter(picture)
        p.setRenderHint(QPainter.Antialiasing)
        for colour, wide in ((QColor(0, 0, 0, 150), 3.4), (QColor(255, 255, 255, 235), 1.6)):
            p.setPen(QPen(colour, wide))
            p.drawEllipse(QPointF(15, 15), 11.5, 11.5)
        p.end()
        _ring.append(QCursor(picture, 15, 15))
    return _ring[0]
