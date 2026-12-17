# penny_figure.py - a picture or diagram the model writes as SVG: each shape is sketched as soon as it is written.
import math
import re

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter
from PySide6.QtWidgets import QApplication

from penny_ink import PLAIN, Sketch
from penny_math import has_math, write as math_write
from penny_motion import CREAM, clock, ease_out, plate
from penny_svg import Reader

STAY_S = 180.0
FADE_S = 0.45
HEAD = 40  # height of the title
BLEED = 60  # drawn this far past the edges too, so nothing is cut off
_ID_ATTR = re.compile(r"""\bid\s*=\s*(?:"([^"]+)"|'([^']+)')""")
_TAG_OPEN = re.compile(r"<\s*([A-Za-z]+)\b")
_TEXT_CONTENT = re.compile(r"<text\b[^>]*>(.*?)</text>", re.I | re.S)
_DEF_TAGS = {"defs", "lineargradient", "radialgradient", "stop"}


def _norm(name):
    return re.sub(r"[\s_-]+", "", (name or "").strip().lower())


def _line_ids(line):
    m_tag = _TAG_OPEN.search(line)
    if m_tag and m_tag.group(1).lower() in _DEF_TAGS:
        return []
    return [a or b for a, b in _ID_ATTR.findall(line)]


class Figure:
    """Same interface as penny_marks.Mark, with persistent SVG source so it can be remembered and edited."""

    kind, text, words, card = "figure", "", None, None

    def __init__(self, event, board):
        self.id = event.get("id") or "figure"
        self.look = getattr(board, "look", PLAIN)
        self.in_world = bool(self.look.inks)
        self.raw_title = (event.get("title") or "").strip()
        self.title = "" if self.in_world else self.raw_title
        x, y, w, h = event["rect"]
        self.rect = QRectF(board.here(x, y), board.here(x + w - 0.01, y + h - 0.01))
        size = event.get("size") or [max(1.0, w), max(1.0, h)]
        self.svg_size = (max(1.0, float(size[0])), max(1.0, float(size[1])))
        self.born = self.touched = clock()
        self.gone = None  # when it starts to fade
        self.todo = []  # Sketches still to draw
        self.now = None  # the one the pen is on
        self.began, self.lasts, self.waited = 0.0, 0.0, 0.0
        self.covered = QRectF()  # where there is something
        self.ended, self.tight = False, None
        self.svg_lines = []  # raw SVG lines from the model (used to move/resize/edit cleanly)
        self.parts = []  # [(name, cx, cy)] in local SVG coordinates
        self.labels = []  # [(words, x, y)] in local SVG coordinates
        self.shape_count = 0
        self._group_ids = []  # stack of active <g id="..."> names while parsing
        self._dpr_override = event.get("dpr")  # optional explicit DPR (used by DPI tests and crisp exports)
        self._board_ref = board
        self.keep_on(board.screen_at(self.rect.center()))
        self._init_surface()
        self._add_world_title()

    def _effective_dpr(self):
        if self._dpr_override:
            return max(1.0, float(self._dpr_override))
        if self._board_ref is not None:
            pt = (self.rect.center() + QPointF(self._board_ref.pos())).toPoint()
            scr = QApplication.screenAt(pt) or QApplication.primaryScreen()
            if scr is not None:
                return max(1.0, float(scr.devicePixelRatio()))
        scr = QApplication.primaryScreen()
        return max(1.0, float(scr.devicePixelRatio())) if scr is not None else 1.0

    def _init_surface(self):
        scale = min(
            self.rect.width() / max(1.0, self.svg_size[0]),
            self.rect.height() / max(1.0, self.svg_size[1]),
        )
        self.reader = Reader(scale, self.look.family, self.look.bold)
        k = self._effective_dpr()
        area = self.area().size()
        pw = max(1, int(math.ceil(area.width() * k)))
        ph = max(1, int(math.ceil(area.height() * k)))
        self.ink = QImage(pw, ph, QImage.Format_ARGB32_Premultiplied)
        self.ink.setDevicePixelRatio(k)
        self.ink.fill(0)
        self.rim = QImage(self.ink) if (not self.title and not self.in_world) else None

    def snapshot_jpeg(self, bg_hex="#151720", quality=88):
        """Render this figure cleanly to JPEG bytes so Penny can take a second look and refine details."""
        box = self.bounds().toAlignedRect()
        w, h = max(64, box.width()), max(64, box.height())
        img = QImage(w, h, QImage.Format_RGB32)
        img.fill(QColor(bg_hex))
        p = QPainter(img)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        p.translate(-box.topLeft())
        self.paint(p)
        p.end()
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "JPEG", quality)
        return bytes(buf.data()), w, h

    def _add_world_title(self):
        if self.in_world and self.raw_title:
            self._ingest(
                f'<text x="0" y="-14" font-size="{26 / self.reader.scale:.0f}" '
                f'fill="{self.look.inks["main"]}">{self.raw_title.replace("<", "")}</text>',
                track=False,
            )

    def keep_on(self, screen):
        pad_x = 52 if self.title else 16
        pad_y = (HEAD + 52) if self.title else 16
        max_w = max(80.0, screen.width() - pad_x)
        max_h = max(80.0, screen.height() - pad_y)
        if self.rect.width() > max_w or self.rect.height() > max_h:
            scale = min(max_w / max(1.0, self.rect.width()), max_h / max(1.0, self.rect.height()))
            c = self.rect.center()
            nw, nh = self.rect.width() * scale, self.rect.height() * scale
            self.rect = QRectF(c.x() - nw / 2, c.y() - nh / 2, nw, nh)
        box = self.frame()
        dx = 0.0
        if box.right() > screen.right() - 8:
            dx = screen.right() - 8 - box.right()
        if box.left() + dx < screen.left() + 8:
            dx = screen.left() + 8 - box.left()
        dy = 0.0
        if box.bottom() > screen.bottom() - 8:
            dy = screen.bottom() - 8 - box.bottom()
        if box.top() + dy < screen.top() + 8:
            dy = screen.top() + 8 - box.top()
        self.rect.translate(dx, dy)

    def area(self):
        return QRectF(self.rect.adjusted(-BLEED, -BLEED, BLEED, BLEED).toAlignedRect())

    def frame(self):
        if not self.title:
            return self.rect
        box = self.rect.adjusted(-18, -18 - HEAD, 18, 18)
        if self.tight is None:
            return box
        since, small = self.tight
        t = ease_out((clock() - since) / 0.35)
        return QRectF(box.topLeft() * (1 - t) + small.topLeft() * t, box.bottomRight() * (1 - t) + small.bottomRight() * t)

    @staticmethod
    def title_font():
        return QFont("Segoe UI Variable Display", 13, QFont.DemiBold)

    # ------------------------------------------------------- metadata & memory
    def _record_part(self, name, center=None):
        name = (name or "").strip()[:32]
        if not name:
            return
        scale = max(1e-6, self.reader.scale)
        pos = (
            round((center.x() - self.rect.left()) / scale),
            round((center.y() - self.rect.top()) / scale),
        ) if center is not None else None
        for i, (old, ox, oy) in enumerate(self.parts):
            if _norm(old) == _norm(name):
                if pos is not None and ox is None:
                    self.parts[i] = (old, pos[0], pos[1])
                return
        if len(self.parts) < 16:
            self.parts.append((name, pos[0] if pos else None, pos[1] if pos else None))

    def _record_label(self, words, at_pt):
        words = " ".join((words or "").split())[:48]
        if not words:
            return
        scale = max(1e-6, self.reader.scale)
        lx = round((at_pt.x() - self.rect.left()) / scale)
        ly = round((at_pt.y() - self.rect.top()) / scale)
        for i, (old, _, _) in enumerate(self.labels):
            if old.lower() == words.lower():
                self.labels[i] = (words, lx, ly)
                return
        if len(self.labels) < 16:
            self.labels.append((words, lx, ly))

    def _track_line(self, line, shapes):
        # Track <g id="..."> blocks so child shapes inherit the group's part name.
        stripped = line.strip()
        if re.match(r"<\s*g\b", stripped, re.I) and not stripped.endswith("/>"):
            ids = _line_ids(stripped)
            self._group_ids.append(ids[0] if ids else None)
            if ids:
                self._record_part(ids[0])
        elif re.match(r"</\s*g\s*>", stripped, re.I) and self._group_ids:
            self._group_ids.pop()
        for pid in _line_ids(stripped):
            center = shapes[0].path.boundingRect().center() if shapes else None
            self._record_part(pid, center)
        active_group = next((g for g in reversed(self._group_ids) if g), None)
        for shape in shapes:
            self.shape_count += 1
            if shape.id:
                self._record_part(shape.id, shape.path.boundingRect().center())
            elif active_group:
                self._record_part(active_group, shape.path.boundingRect().center())
            if shape.tag == "text" and shape.words and shape.at is not None:
                self._record_label(shape.words, shape.at)

    def summary(self, board=None, shown=1280, max_chars=240):
        """Compact single-line summary for Board/Stage notes and history."""
        k = 1.0
        if board is not None:
            screen = board.screen_at(self.rect.center())
            if screen.width() > 0 and screen.height() > 0:
                k = min(1.0, shown / max(screen.width(), screen.height()))
            rx = round((self.rect.x() - screen.x()) * k)
            ry = round((self.rect.y() - screen.y()) * k)
            rw = round(self.rect.width() * k)
            rh = round(self.rect.height() * k)
        else:
            rx, ry, rw, rh = (round(v) for v in (self.rect.x(), self.rect.y(), self.rect.width(), self.rect.height()))
        sw, sh = round(self.svg_size[0]), round(self.svg_size[1])
        head = f"@{self.id}"
        if self.raw_title:
            head += f' "{self.raw_title[:40]}"'
        head += f" ({rx} {ry} {rw}x{rh}, svg {sw}x{sh})"
        bits = [head]
        if self.parts:
            p_txt = ", ".join(f"{n}({x},{y})" if x is not None else n for n, x, y in self.parts[:8])
            bits.append("parts: " + p_txt)
        if self.labels:
            l_txt = ", ".join(f'"{w}"({x},{y})' for w, x, y in self.labels[:8])
            bits.append("labels: " + l_txt)
        if not self.parts and not self.labels and self.shape_count:
            bits.append(f"{self.shape_count} shapes")
        out = "; ".join(bits)
        return out if len(out) <= max_chars else out[: max_chars - 1] + "…"

    # ------------------------------------------------------- the shapes
    def _ingest(self, line, track=True, instant=False):
        shapes = self.reader.read(line)
        for shape in shapes:
            shape.path.translate(self.rect.topLeft())
            if shape.at is not None:
                shape.at += self.rect.topLeft()
            if shape.fill is not None and hasattr(shape.fill, "stops"):
                shape.fill = moved(shape.fill, self.rect.topLeft())
            sketch = Sketch(shape, self.look)
            self.covered = self.covered.united(sketch.bounds)
            if instant:
                self.keep(sketch)
            else:
                self.todo.append(sketch)
        if track:
            self._track_line(line, shapes)

    def add(self, line):
        """One more line of SVG."""
        self.svg_lines.append(line)
        self.gone = None
        self._ingest(line, track=True, instant=False)
        self.touched = clock()

    def _rebuild(self, instant=True):
        """Re-render all stored SVG lines at the current rect and scale."""
        self.todo, self.now, self.waited = [], None, 0.0
        self.covered, self.tight = QRectF(), None
        self.parts, self.labels, self.shape_count, self._group_ids = [], [], 0, []
        self._init_surface()
        self._add_world_title()
        for line in self.svg_lines:
            self._ingest(line, track=True, instant=instant)
        self.ended = bool(self.svg_lines)  # the panel closes in around all of it again, labels included
        self.gone = None
        self.touched = clock()

    def remove_part(self, part):
        """Drop a named part (element id, <g id="..."> block, or matching <text>) and re-render."""
        target = _norm(part)
        if not target:
            return False
        kept = []
        removed = False
        skip_group_depth = 0
        for line in self.svg_lines:
            s = line.strip()
            if skip_group_depth > 0:
                if re.match(r"<\s*g\b", s, re.I) and not s.endswith("/>"):
                    skip_group_depth += 1
                elif re.match(r"</\s*g\s*>", s, re.I):
                    skip_group_depth -= 1
                removed = True
                continue
            ids = [_norm(i) for i in _line_ids(s)]
            if any(i == target or target in i for i in ids):
                if re.match(r"<\s*g\b", s, re.I) and not s.endswith("/>") and not re.search(r"</\s*g\s*>", s, re.I):
                    skip_group_depth = 1
                removed = True
                continue
            tm = _TEXT_CONTENT.search(s)
            if tm and target in _norm(re.sub(r"<[^>]+>", "", tm.group(1))):
                removed = True
                continue
            kept.append(line)
        if removed:
            self.svg_lines = kept
            self._rebuild(instant=True)
        return removed

    def move_to(self, at_global, board):
        """Move the drawing's top-left to a new screen position, keeping its shapes sharp."""
        pos = board.here(*at_global)
        self.rect.moveTopLeft(pos)
        self.keep_on(board.screen_at(self.rect.center()))
        self._rebuild(instant=True)

    def resize_to(self, new_w, new_h, board, at_global=None):
        """Resize (and optionally move) the drawing cleanly in vector space."""
        screen = board.screen_at(self.rect.center())
        w = max(60.0, min(float(new_w), max(120.0, screen.width() - 32)))
        h = max(60.0, min(float(new_h), max(120.0, screen.height() - 32)))
        if at_global is not None:
            pos = board.here(*at_global)
            self.rect = QRectF(pos.x(), pos.y(), w, h)
        else:
            c = self.rect.center()
            self.rect = QRectF(c.x() - w / 2, c.y() - h / 2, w, h)
        self.keep_on(board.screen_at(self.rect.center()))
        self._rebuild(instant=True)

    def scale_by(self, factor, board):
        """Scale the drawing around its center while keeping SVG coordinates unchanged."""
        screen = board.screen_at(self.rect.center())
        room = min((screen.width() - 120) / max(1.0, self.rect.width()), (screen.height() - 150) / max(1.0, self.rect.height()))
        f = min(max(0.35, min(3.0, float(factor))), max(1.0, room) if factor > 1 else 3.0)  # both ways alike, or it is cut off
        self.resize_to(self.rect.width() * f, self.rect.height() * f, board)

    def redraw_with(self, event, board):
        """Clear this drawing's contents so incoming SVG redraws it in place under the same id."""
        if "rect" in event:
            x, y, w, h = event["rect"]
            self.rect = QRectF(board.here(x, y), board.here(x + w - 0.01, y + h - 0.01))
        if "size" in event:
            self.svg_size = (max(1.0, float(event["size"][0])), max(1.0, float(event["size"][1])))
        if "title" in event:
            self.raw_title = (event.get("title") or "").strip()
            self.title = "" if self.in_world else self.raw_title
        self.keep_on(board.screen_at(self.rect.center()))
        self.svg_lines = []
        self._rebuild(instant=True)

    def finish(self):
        """It is complete: once all is drawn, the panel closes in around what is really there."""
        self.ended = True

    def tighten(self):
        self.ended = False
        if not self.title or self.covered.isEmpty():
            return
        box = self.covered.intersected(self.area()).adjusted(-18, -14 - HEAD, 18, 16)
        title = QFontMetricsF(self.title_font()).horizontalAdvance(self.title) + 44
        if box.width() < title:
            box.adjust((box.width() - title) / 2, 0, (title - box.width()) / 2, 0)
        self.tight = (clock(), box)
        self.touched = clock()

    def keep(self, sketch):
        """Done: from now on it is part of the picture."""
        for image, paint in ((self.rim, sketch.paint_rim), (self.ink, sketch.paint)):
            if image is not None:
                p = QPainter(image)
                p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
                p.translate(-self.area().topLeft())
                paint(p)
                p.end()

    # ------------------------------------------------------- drawing it
    def step(self, dt, pen=None):
        """On to the next shape when this one is done and the pen is there. True when it starts one."""
        now = clock()
        if self.now is not None and now - self.began >= self.lasts:
            self.keep(self.now)
            self.now, self.touched = None, now
        if self.now is None and self.todo:
            start, self.waited = self.todo[0].start(), self.waited + dt
            far = math.hypot(pen.x() - start.x(), pen.y() - start.y()) if pen is not None else 1e9
            hurry = min(3.0, 1 + 0.035 * len(self.todo))  # more waiting: a slightly quicker hand
            if far > 22 and self.waited < (0.5 if self.covered.isEmpty() or now - self.born < 0.6 else 0.20) / hurry:
                return False
            self.now, self.waited = self.todo.pop(0), 0.0
            self.began, self.lasts = now, self.now.draw_s / hurry
            return True
        if self.now is None and self.ended:
            self.tighten()
        return False

    def share(self):
        return min(1.0, (clock() - self.began) / max(0.001, self.lasts))

    def pen_at(self):
        """Where the pen is while it draws, or where it is needed next; None when it is free."""
        if self.gone is not None:
            return None
        if self.now is not None:
            return self.now.pen(self.share())
        return QPointF(self.todo[0].start()) if self.todo else None

    def drawing(self):
        return self.now is not None

    # --------------------------------------------------------- as a Mark
    @staticmethod
    def there():
        return True

    def opacity(self):
        now = clock()
        if self.gone is None and not self.in_world and now - self.touched > STAY_S:
            self.gone = now
        return 1.0 if self.gone is None else max(0.0, 1 - (now - self.gone) / FADE_S)

    def vanish(self):
        self.gone = self.gone or clock()

    def moving(self):
        now = clock()
        return (self.now is not None or bool(self.todo) or self.gone is not None or self.ended
                or now - self.born < 0.5 or now - self.touched < 0.5)

    def start(self):
        return None

    def anchor(self):
        return self.rect.center()

    def bounds(self):
        if not self.title:
            return self.area()
        return self.frame().adjusted(-34, -34, 34, 46).united(self.area())

    def changing(self):
        """Only this much of it looks different now."""
        now = clock()
        if self.gone is not None or now - self.born < 0.5 or self.ended or (self.tight and now - self.tight[0] < 0.5):
            return self.bounds()
        return self.now.bounds if self.now is not None else QRectF()

    def paint(self, p):
        whole, since = self.opacity(), clock() - self.born
        p.save()
        p.setOpacity(whole)
        if self.title:
            opened, box = ease_out(since / 0.34), self.frame()
            p.setOpacity(whole * opened)
            p.save()
            p.translate(box.center())
            p.scale(0.965 + 0.035 * opened, 0.965 + 0.035 * opened)
            p.translate(-box.center())
            plate(p, box, 20)
            tfont = self.title_font()
            if has_math(self.title):
                mbox = math_write(self.title, tfont)
                p.save()
                p.translate(box.x() + 22, box.y() + 13 + 15 + (mbox.up - mbox.down) * 0.5)
                p.fillPath(mbox.path, CREAM)
                p.restore()
            else:
                p.setPen(CREAM)
                p.setFont(tfont)
                p.drawText(QRectF(box.x() + 22, box.y() + 13, box.width() - 44, 30), Qt.AlignLeft | Qt.AlignVCenter, self.title)
            p.restore()
        p.setOpacity(whole)
        corner, t = self.area().topLeft(), self.share() if self.now is not None else 0.0
        if self.rim is not None:
            p.drawImage(corner, self.rim)
            if self.now is not None:
                self.now.paint_rim(p, t)
        p.drawImage(corner, self.ink)
        if self.now is not None:
            self.now.paint(p, t)
        p.restore()


def moved(gradient, by):
    if hasattr(gradient, "finalStop"):
        gradient.setStart(gradient.start() + by)
        gradient.setFinalStop(gradient.finalStop() + by)
    else:
        gradient.setCenter(gradient.center() + by)
        gradient.setFocalPoint(gradient.focalPoint() + by)
    return gradient
