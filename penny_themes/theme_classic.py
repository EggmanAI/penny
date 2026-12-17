# penny_themes/theme_classic.py - Classic theme (default): warm yellow minimal pencil with blue & gold voice line.
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient

from penny_character import LEAD, Penny, paint_penny
from penny_motion import faded

PALETTE = {
    "bg": "#181a22",
    "sidebar": "#13151c",
    "card": "#222531",
    "card_hover": "#2a2e3d",
    "border": "#323646",
    "text": "#fffdf8",
    "quiet": "#a9b0c0",
    "accent": "#ffc636",
    "accent_hover": "#ffd666",
    "accent_fg": "#1e2028",
    "voice_yours": "#3d8bff",
    "voice_hers": "#f7a912",
    "glow": "#1f7bff",
    "glow_ask": "#ff9d3c",
    "default_ink": "#2f7df6",
    "ok": "#34c759",
    "warn": "#ff9d3c",
    "danger": "#e05a68",
}


class ClassicIndicator:
    def __init__(self):
        self._penny = Penny(yours=PALETTE["voice_yours"], hers=PALETTE["voice_hers"])

    @property
    def heat(self) -> float:
        return self._penny.heat

    def closed(self) -> bool:
        return self._penny.closed()

    def step(self, dt, mode, bands, level, there, away=False):
        self._penny.step(dt, mode, bands, level, there, away)

    def paint(self, p, rect: QRectF):
        tip = QPointF(rect.center().x() + 22, rect.bottom() - 46)
        self._penny.paint(p, tip)


def paint_pointer(p, ink=None):
    paint_penny(p, 48, 14, ink=ink or LEAD)


def paint_emblem(p, rect: QRectF):
    w, h = rect.width(), rect.height()
    sky = QLinearGradient(rect.topLeft(), rect.bottomRight())
    sky.setColorAt(0, QColor("#5aa2ff"))
    sky.setColorAt(1, QColor("#1f5fe0"))
    p.setPen(Qt.NoPen)
    p.setBrush(sky)
    p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), w * 0.24, w * 0.24)
    p.save()
    p.translate(rect.left() + w * 0.34, rect.top() + h * 0.84)
    p.rotate(26)
    long = w * 0.72
    paint_penny(p, long, long * 0.31)
    p.restore()


def paint_preview(p, r: QRectF, compact: bool = False):
    p.setPen(QPen(QColor(PALETTE["border"]), 1.2))
    p.setBrush(QColor("#12141b"))
    p.drawRoundedRect(r, 12, 12)
    p.save()
    clip = QPainterPath()
    clip.addRoundedRect(r, 12, 12)
    p.setClipPath(clip)
    glow = QRadialGradient(QPointF(r.right(), r.top()), r.height() * 0.95)
    glow.setColorAt(0, faded(QColor(PALETTE["glow"]), 0.55))
    glow.setColorAt(1, faded(QColor(PALETTE["glow"]), 0.0))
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
    base_y = r.bottom() - (20 if compact else 28)
    x_end = r.right() - (26 if compact else 46)
    x_start = card.right() + 14
    wave = QPainterPath(QPointF(x_start, base_y))
    for i in range(1, 25):
        t = i / 24
        wx = x_start + (x_end - x_start) * t
        wy = base_y + (5.5 if compact else 10.5) * math.sin(t * 22) * t
        wave.lineTo(wx, wy)
    p.setPen(QPen(QColor(PALETTE["voice_hers"]), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPath(wave)
    p.save()
    p.translate(x_end, base_y)
    p.rotate(14)
    paint_penny(p, 38 if compact else 54, 11 if compact else 15)
    p.restore()
    p.restore()


THEME = {
    "id": "classic",
    "name": "Classic",
    "subtitle": "Warm yellow pencil with blue & gold voice line",
    "order": 1,
    "palette": PALETTE,
    "make_indicator": ClassicIndicator,
    "paint_pointer": paint_pointer,
    "paint_emblem": paint_emblem,
    "paint_preview": paint_preview,
}
