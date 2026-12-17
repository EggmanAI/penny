# penny_themes/theme_blue.py - Blue theme: the earlier thin blue voice line (from commit b258dc0 freedive_look.py).
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient

from penny_character import LEAD, paint_penny
from penny_motion import faded

BLUE_LIGHT, BLUE_DEEP = QColor("#7fe3ff"), QColor("#1f7bff")
AMBER_LIGHT, AMBER_DEEP = QColor("#ffe0a3"), QColor("#ff9d3c")
BLUE_BODY = (QColor("#80c4ff"), QColor("#388bff"), QColor("#1857c7"))

PALETTE = {
    "bg": "#111724",
    "sidebar": "#0d121d",
    "card": "#182133",
    "card_hover": "#202c42",
    "border": "#2a3852",
    "text": "#f4f8ff",
    "quiet": "#9bb0cc",
    "accent": "#3894ff",
    "accent_hover": "#5eabff",
    "accent_fg": "#ffffff",
    "voice_yours": "#7fe3ff",
    "voice_hers": "#1f7bff",
    "glow": "#1f7bff",
    "glow_ask": "#ff9d3c",
    "default_ink": "#2986ff",
    "ok": "#34c759",
    "warn": "#ff9d3c",
    "danger": "#e05a68",
}


class BlueVoiceLine:
    """Thin layered blue voice wave recovered from freedive_look.VoiceLine (b258dc0)."""

    LINE = 154.0

    def __init__(self):
        self.heat = 0.0
        self.phase = 0.0
        self.shown = 0.0
        self.mode = "listening"

    def closed(self) -> bool:
        return self.shown < 0.01

    def step(self, dt, mode, bands, level, there, away=False):
        del bands, away
        self.mode = mode
        rate = 24.0 if level > self.heat else 8.0
        self.heat += (level - self.heat) * (1 - math.exp(-dt * rate))
        self.phase += dt * (1.0 + 1.2 * self.heat)
        self.shown = min(1.0, self.shown + dt * 5.0) if there else max(0.0, self.shown - dt * 4.5)

    def paint(self, p, rect: QRectF):
        ease_v = 1 - (1 - self.shown) ** 3
        half = self.LINE / 2 * ease_v
        if half < 2:
            return
        cx, cy = rect.center().x(), rect.bottom() - 56
        light, deep = (AMBER_LIGHT, AMBER_DEEP) if self.mode == "asking" else (BLUE_LIGHT, BLUE_DEEP)
        waves = (
            (0.55, 2.1, -5.2, deep, 0.75, 1.6),
            (0.75, 1.5, 4.1, deep, 0.90, 1.8),
            (1.00, 1.8, 6.5, light, 1.00, 2.4),
        )
        tall = 1.2 + 15.0 * min(1.0, self.heat)
        paths = []
        for height, count, speed, colour, opacity, width in waves:
            path = QPainterPath()
            for k in range(61):
                u = k / 30 - 1
                y = math.sin(u * math.pi * count + self.phase * speed) * tall * height * (1 - u * u) ** 2
                pt = QPointF(cx + u * half, cy + y)
                path.lineTo(pt) if k else path.moveTo(pt)
            paths.append((path, colour, opacity, width))
        shadow = QLinearGradient(cx - half, 0, cx + half, 0)
        for at, alpha in ((0, 0), (0.22, 42), (0.78, 42), (1, 0)):
            shadow.setColorAt(at, QColor(0, 14, 40, alpha))
        p.save()
        p.setOpacity(p.opacity() * ease_v)
        for path, _, _, width in paths:
            p.strokePath(path, QPen(shadow, width + 3.2, Qt.SolidLine, Qt.FlatCap))
        for path, colour, opacity, width in paths:
            fade = QLinearGradient(cx - half, 0, cx + half, 0)
            clear, full = faded(colour, 0.0), faded(colour, opacity)
            fade.setColorAt(0, clear)
            fade.setColorAt(1, clear)
            if self.mode == "working":
                dim = faded(colour, opacity * 0.4)
                at = 0.5 + 0.36 * math.sin(self.phase * 4)
                fade.setColorAt(0.08, dim)
                fade.setColorAt(0.92, dim)
                fade.setColorAt(max(0.09, at - 0.14), dim)
                fade.setColorAt(at, QColor("#ffffff"))
                fade.setColorAt(min(0.91, at + 0.14), dim)
            else:
                fade.setColorAt(0.2, full)
                fade.setColorAt(0.8, full)
            p.strokePath(path, QPen(fade, width, Qt.SolidLine, Qt.RoundCap))
        p.restore()


def paint_pointer(p, ink=None):
    paint_penny(p, 48, 14, ink=ink or LEAD, body_colors=BLUE_BODY)


def paint_emblem(p, rect: QRectF):
    w, h = rect.width(), rect.height()
    bg = QLinearGradient(rect.topLeft(), rect.bottomRight())
    bg.setColorAt(0, QColor("#183058"))
    bg.setColorAt(1, QColor("#0d1a33"))
    p.setPen(QPen(QColor("#3894ff"), 1.2))
    p.setBrush(bg)
    p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), w * 0.24, w * 0.24)
    cy = rect.center().y()
    for amp, col, pw in ((0.14, BLUE_DEEP, 2.0), (0.22, BLUE_LIGHT, 2.4)):
        path = QPainterPath()
        for k in range(25):
            u = k / 12 - 1
            x = rect.center().x() + u * w * 0.36
            y = cy + math.sin(u * math.pi * 1.8) * h * amp * (1 - u * u)
            path.lineTo(x, y) if k else path.moveTo(x, y)
        p.strokePath(path, QPen(col, pw, Qt.SolidLine, Qt.RoundCap))


def paint_preview(p, r: QRectF, compact: bool = False):
    p.setPen(QPen(QColor(PALETTE["border"]), 1.2))
    p.setBrush(QColor("#0b101b"))
    p.drawRoundedRect(r, 12, 12)
    p.save()
    clip = QPainterPath()
    clip.addRoundedRect(r, 12, 12)
    p.setClipPath(clip)
    glow = QRadialGradient(QPointF(r.right(), r.top()), r.height() * 0.95)
    glow.setColorAt(0, faded(BLUE_DEEP, 0.65))
    glow.setColorAt(1, faded(BLUE_DEEP, 0.0))
    p.fillRect(r, glow)
    card = QRectF(r.left() + 14, r.top() + 14, r.width() * 0.44, r.height() - 28)
    p.setPen(QPen(QColor(PALETTE["border"]), 1))
    p.setBrush(QColor(PALETTE["card"]))
    p.drawRoundedRect(card, 9, 9)
    p.setPen(Qt.NoPen)
    p.setBrush(faded(QColor(PALETTE["text"]), 0.72))
    p.drawRoundedRect(QRectF(card.left() + 10, card.top() + (10 if compact else 14), card.width() * 0.56, 5 if compact else 7), 3, 3)
    p.setBrush(faded(QColor(PALETTE["quiet"]), 0.45))
    p.drawRoundedRect(QRectF(card.left() + 10, card.top() + (20 if compact else 28), card.width() * 0.76, 4 if compact else 6), 3, 3)
    btn = QRectF(card.left() + 10, card.bottom() - (22 if compact else 30), card.width() - 20, 14 if compact else 20)
    p.setBrush(QColor(PALETTE["accent"]))
    p.drawRoundedRect(btn, 5, 5)
    # Thin glowing blue voice line on right side
    ind = BlueVoiceLine()
    ind.shown = 1.0
    ind.heat = 0.68
    ind.phase = 1.2
    ind.LINE = (r.right() - card.right() - 28)
    box = QRectF(card.right() + 6, r.top(), r.right() - card.right() - 12, r.height() + (12 if compact else 0))
    ind.paint(p, box)
    p.restore()


THEME = {
    "id": "blue",
    "name": "Blue",
    "subtitle": "Clean glowing blue voice line and cool blue panels",
    "order": 3,
    "palette": PALETTE,
    "make_indicator": BlueVoiceLine,
    "paint_pointer": paint_pointer,
    "paint_emblem": paint_emblem,
    "paint_preview": paint_preview,
}
