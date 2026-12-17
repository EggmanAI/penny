from __future__ import annotations

import argparse
import math
import random
import sys
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QWidget


def _clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else (1.0 if value > 1.0 else value)


def _make_grain_tile(
    seed: int,
    side: int,
    rgb: tuple[int, int, int],
    spread: int,
    alpha: int,
) -> QImage:
    """Create a tileable RGBA8888 premultiplied grain patch without per-pixel Python loops."""
    rng = random.Random(seed)
    raw = rng.randbytes(side * side)
    r0, g0, b0 = rgb
    lut: list[bytes] = []
    # Precompute premultiplied RGBA bytes for every possible byte value.
    for byte_val in range(256):
        delta = int(((byte_val / 255.0) - 0.5) * 2.0 * spread)
        a = alpha
        r = max(0, min(255, r0 + delta))
        g = max(0, min(255, g0 + delta))
        b = max(0, min(255, b0 + delta))
        pr = (r * a + 127) // 255
        pg = (g * a + 127) // 255
        pb = (b * a + 127) // 255
        lut.append(bytes((pr, pg, pb, a)))
    buf = b"".join(lut[b] for b in raw)
    img = QImage(buf, side, side, side * 4, QImage.Format.Format_RGBA8888_Premultiplied)
    return img.copy()


def _new_canvas(size: QSize, scale: float, fill: QColor) -> QImage:
    pw = max(1, int(round(size.width() * scale)))
    ph = max(1, int(round(size.height() * scale)))
    img = QImage(pw, ph, QImage.Format.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(scale)
    img.fill(fill)
    return img


class World:
    name: str
    dark: bool
    texture: str
    inks: dict[str, str]

    def safe_area(self, size: QSize) -> QRectF:
        raise NotImplementedError

    def background(self, size: QSize, scale: float) -> QImage:
        raise NotImplementedError

    def paint_live(self, p: QPainter, size: QSize, t: float) -> None:
        raise NotImplementedError

    def live_areas(self, size: QSize, t: float) -> list[QRectF]:
        raise NotImplementedError

    def paint_entrance(self, p: QPainter, size: QSize, picture: QImage, t: float) -> None:
        raise NotImplementedError


class BlackboardWorld(World):
    name = "blackboard"
    dark = True
    texture = "chalk"
    inks = {
        "main": "#F3F2E8",
        "quiet": "#B4C2B8",
        "red": "#F48C8C",
        "orange": "#F6B479",
        "yellow": "#F6E28B",
        "green": "#9CE0A8",
        "blue": "#96CEF5",
        "purple": "#CFA8F5",
    }

    def __init__(self) -> None:
        # Fixed dust mote descriptors keep paint_live and live_areas consistent and cheap.
        rng = random.Random(4109)
        self._motes: list[tuple[float, float, float, float, float, float, float]] = []
        for _ in range(18):
            # Keep motes mostly in the warm overhead light near the upper third and edges.
            x_frac = rng.uniform(0.10, 0.90)
            y_start = rng.uniform(0.05, 0.34)
            speed = rng.uniform(0.008, 0.018)
            sway_amp = rng.uniform(4.0, 12.0)
            sway_freq = rng.uniform(0.35, 0.85)
            phase = rng.uniform(0.0, math.tau)
            radius = rng.uniform(0.85, 1.65)
            self._motes.append((x_frac, y_start, speed, sway_amp, sway_freq, phase, radius))

    def _frame_metrics(self, size: QSize) -> tuple[float, float]:
        w = float(size.width())
        h = float(size.height())
        frame = max(18.0, min(w, h) * 0.032)
        ledge_h = max(20.0, h * 0.030)
        return frame, ledge_h

    def safe_area(self, size: QSize) -> QRectF:
        w = float(size.width())
        h = float(size.height())
        frame, ledge_h = self._frame_metrics(size)
        pad_x = max(22.0, w * 0.028)
        pad_top = max(22.0, h * 0.032)
        # Leave clearance above the chalk pieces and wooden eraser resting on the ledge.
        eraser_clearance = max(36.0, h * 0.048)
        left = frame + pad_x
        top = frame + pad_top
        right = w - frame - pad_x
        bottom = h - frame - ledge_h - eraser_clearance
        return QRectF(left, top, max(1.0, right - left), max(1.0, bottom - top))

    def background(self, size: QSize, scale: float) -> QImage:
        w = float(size.width())
        h = float(size.height())
        img = _new_canvas(size, scale, QColor("#1C2A24"))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        self._paint_slate(p, w, h)
        self._paint_smudges(p, w, h)
        self._paint_overhead_light(p, w, h)
        self._paint_wood_frame(p, size, w, h)
        self._paint_chalk_ledge(p, size, w, h)

        p.end()
        return img

    def _paint_slate(self, p: QPainter, w: float, h: float) -> None:
        base_grad = QRadialGradient(w * 0.50, h * 0.36, max(w, h) * 0.72)
        base_grad.setColorAt(0.0, QColor("#253730"))
        base_grad.setColorAt(0.55, QColor("#1E2D27"))
        base_grad.setColorAt(1.0, QColor("#141F1B"))
        p.fillRect(QRectF(0, 0, w, h), base_grad)

        # Two coprime noise tiles prevent visible tiling across large monitors.
        fine_tile = _make_grain_tile(101, 127, (175, 190, 180), spread=95, alpha=16)
        coarse_tile = _make_grain_tile(107, 179, (40, 56, 48), spread=80, alpha=18)
        p.fillRect(QRectF(0, 0, w, h), QBrush(fine_tile))
        p.save()
        p.scale(1.6, 1.6)
        p.fillRect(QRectF(0, 0, w / 1.6 + 2, h / 1.6 + 2), QBrush(coarse_tile))
        p.restore()

    def _paint_smudges(self, p: QPainter, w: float, h: float) -> None:
        # Low-res offscreen layer gives natural soft feathering when smoothly scaled up.
        lw, lh = 200, 112
        layer = QImage(lw, lh, QImage.Format.Format_ARGB32_Premultiplied)
        layer.fill(Qt.GlobalColor.transparent)
        lp = QPainter(layer)
        lp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rng = random.Random(202601)

        # Broad ghost clouds from old lessons, kept faint so the middle stays calm.
        for _ in range(30):
            cx = rng.uniform(lw * 0.08, lw * 0.92)
            cy = rng.uniform(lh * 0.10, lh * 0.86)
            rx = rng.uniform(lw * 0.08, lw * 0.24)
            ry = rng.uniform(lh * 0.07, lh * 0.20)
            in_center = (lw * 0.18 < cx < lw * 0.82) and (lh * 0.18 < cy < lh * 0.78)
            alpha = rng.randint(4, 10) if in_center else rng.randint(8, 16)
            rad = max(rx, ry)
            grad = QRadialGradient(cx, cy, rad)
            grad.setColorAt(0.0, QColor(232, 236, 226, alpha))
            grad.setColorAt(0.55, QColor(218, 226, 215, alpha // 2))
            grad.setColorAt(1.0, QColor(218, 226, 215, 0))
            lp.save()
            lp.translate(cx, cy)
            lp.scale(rx / rad, ry / rad)
            lp.translate(-cx, -cy)
            lp.fillRect(QRectF(cx - rad, cy - rad, rad * 2, rad * 2), grad)
            lp.restore()

        # Soft sweeping wiped eraser marks built from feathered dabs instead of hard strokes.
        for wipe_i in range(20):
            x0 = rng.uniform(lw * 0.06, lw * 0.68)
            y0 = rng.uniform(lh * 0.12, lh * 0.84)
            span = rng.uniform(lw * 0.14, lw * 0.36)
            arc = rng.uniform(-7.0, 7.0)
            is_clean_swipe = wipe_i >= 14
            dab_r = rng.uniform(5.5, 11.5)
            steps = 11
            for s in range(steps):
                u = s / (steps - 1)
                fade = math.sin(u * math.pi)
                dx = x0 + span * u
                dy = y0 + math.sin(u * math.pi) * arc
                if is_clean_swipe:
                    a = max(1, int(round(rng.randint(8, 14) * fade)))
                    col = QColor(16, 26, 22, a)
                else:
                    a = max(1, int(round(rng.randint(4, 8) * fade)))
                    col = QColor(234, 238, 228, a)
                grad = QRadialGradient(dx, dy, dab_r)
                grad.setColorAt(0.0, col)
                grad.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
                lp.fillRect(QRectF(dx - dab_r, dy - dab_r, dab_r * 2, dab_r * 2), grad)

        # Extra chalky buildup tucked just above the bottom tray where dust settles.
        ledge_haze = QLinearGradient(0, lh * 0.78, 0, lh * 0.94)
        ledge_haze.setColorAt(0.0, QColor(232, 235, 226, 0))
        ledge_haze.setColorAt(0.65, QColor(232, 235, 226, 15))
        ledge_haze.setColorAt(1.0, QColor(232, 235, 226, 24))
        lp.fillRect(QRectF(lw * 0.04, lh * 0.78, lw * 0.92, lh * 0.16), ledge_haze)

        lp.end()
        p.drawImage(QRectF(0, 0, w, h), layer)

    def _paint_overhead_light(self, p: QPainter, w: float, h: float) -> None:
        # Soft warm classroom lamp wash falling from above.
        lamp = QRadialGradient(w * 0.50, -h * 0.10, max(w * 0.62, h * 0.78))
        lamp.setColorAt(0.0, QColor(255, 244, 214, 34))
        lamp.setColorAt(0.40, QColor(246, 238, 210, 15))
        lamp.setColorAt(0.75, QColor(220, 228, 210, 4))
        lamp.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(0, 0, w, h), lamp)

    def _paint_wood_frame(self, p: QPainter, size: QSize, w: float, h: float) -> None:
        f, _ = self._frame_metrics(size)

        # Inward shadow cast by the raised wooden border onto the slate.
        top_sh = QLinearGradient(0, f, 0, f + f * 0.85)
        top_sh.setColorAt(0.0, QColor(0, 0, 0, 115))
        top_sh.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(f, f, w - 2 * f, f * 0.85), top_sh)

        bot_sh = QLinearGradient(0, h - f, 0, h - f - f * 0.55)
        bot_sh.setColorAt(0.0, QColor(0, 0, 0, 75))
        bot_sh.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(f, h - f - f * 0.55, w - 2 * f, f * 0.55), bot_sh)

        left_sh = QLinearGradient(f, 0, f + f * 0.60, 0)
        left_sh.setColorAt(0.0, QColor(0, 0, 0, 80))
        left_sh.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(f, f, f * 0.60, h - 2 * f), left_sh)

        right_sh = QLinearGradient(w - f, 0, w - f - f * 0.60, 0)
        right_sh.setColorAt(0.0, QColor(0, 0, 0, 80))
        right_sh.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(w - f - f * 0.60, f, f * 0.60, h - 2 * f), right_sh)

        sides = [
            (
                "top",
                QPolygonF([QPointF(0, 0), QPointF(w, 0), QPointF(w - f, f), QPointF(f, f)]),
                QLinearGradient(0, 0, 0, f),
                True,
            ),
            (
                "bottom",
                QPolygonF([QPointF(f, h - f), QPointF(w - f, h - f), QPointF(w, h), QPointF(0, h)]),
                QLinearGradient(0, h - f, 0, h),
                True,
            ),
            (
                "left",
                QPolygonF([QPointF(0, 0), QPointF(f, f), QPointF(f, h - f), QPointF(0, h)]),
                QLinearGradient(0, 0, f, 0),
                False,
            ),
            (
                "right",
                QPolygonF([QPointF(w - f, f), QPointF(w, 0), QPointF(w, h), QPointF(w - f, h - f)]),
                QLinearGradient(w - f, 0, w, 0),
                False,
            ),
        ]

        rng = random.Random(3091)
        for name, poly, grad, horizontal in sides:
            if name == "top":
                grad.setColorAt(0.0, QColor("#4A2F1C"))
                grad.setColorAt(0.35, QColor("#7B5233"))
                grad.setColorAt(0.82, QColor("#634025"))
                grad.setColorAt(1.0, QColor("#3B2314"))
            elif name == "bottom":
                grad.setColorAt(0.0, QColor("#8D603B"))
                grad.setColorAt(0.25, QColor("#6F492C"))
                grad.setColorAt(0.80, QColor("#53341E"))
                grad.setColorAt(1.0, QColor("#362011"))
            elif name == "left":
                grad.setColorAt(0.0, QColor("#462C1A"))
                grad.setColorAt(0.40, QColor("#734B2E"))
                grad.setColorAt(0.85, QColor("#5B3A22"))
                grad.setColorAt(1.0, QColor("#3A2213"))
            else:
                grad.setColorAt(0.0, QColor("#3A2213"))
                grad.setColorAt(0.18, QColor("#5E3D24"))
                grad.setColorAt(0.62, QColor("#754D30"))
                grad.setColorAt(1.0, QColor("#452A18"))

            p.save()
            clip = QPainterPath()
            clip.addPolygon(poly)
            clip.closeSubpath()
            p.setClipPath(clip)
            p.fillPath(clip, grad)

            # Subtle organic wood grain streaks along each frame rail.
            p.setBrush(Qt.BrushStyle.NoBrush)
            for _ in range(26):
                dark_grain = rng.random() < 0.65
                color = QColor(36, 20, 10, rng.randint(24, 52)) if dark_grain else QColor(168, 122, 82, rng.randint(16, 36))
                pen = QPen(color, rng.uniform(0.8, 2.1))
                p.setPen(pen)
                if horizontal:
                    y_base = (rng.uniform(1.0, f - 1.0)) if name == "top" else (h - rng.uniform(1.0, f - 1.0))
                    path = QPainterPath(QPointF(0, y_base))
                    steps = 6
                    for i in range(1, steps + 1):
                        x_pt = w * i / steps
                        y_pt = y_base + rng.uniform(-2.2, 2.2)
                        path.lineTo(x_pt, y_pt)
                    p.drawPath(path)
                else:
                    x_base = rng.uniform(1.0, f - 1.0) if name == "left" else (w - rng.uniform(1.0, f - 1.0))
                    path = QPainterPath(QPointF(x_base, 0))
                    steps = 5
                    for i in range(1, steps + 1):
                        y_pt = h * i / steps
                        x_pt = x_base + rng.uniform(-2.0, 2.0)
                        path.lineTo(x_pt, y_pt)
                    p.drawPath(path)

            # Subtle worn scuffs along the inner rim where hands and erasers brush.
            for _ in range(7):
                scuff_a = rng.randint(12, 26)
                p.setPen(QPen(QColor(200, 174, 140, scuff_a), rng.uniform(1.2, 3.0)))
                if horizontal:
                    sx = rng.uniform(f, w - f)
                    sy = f - rng.uniform(2.0, 6.0) if name == "top" else h - f + rng.uniform(2.0, 6.0)
                    p.drawLine(QPointF(sx, sy), QPointF(sx + rng.uniform(14.0, 44.0), sy))
                else:
                    sx = f - rng.uniform(2.0, 6.0) if name == "left" else w - f + rng.uniform(2.0, 6.0)
                    sy = rng.uniform(f, h - f)
                    p.drawLine(QPointF(sx, sy), QPointF(sx, sy + rng.uniform(14.0, 38.0)))
            p.restore()

        # Crisp miter joint seams and recessed inner lip.
        p.setPen(QPen(QColor(26, 15, 8, 175), 1.3))
        p.drawLine(QPointF(0, 0), QPointF(f, f))
        p.drawLine(QPointF(w, 0), QPointF(w - f, f))
        p.drawLine(QPointF(0, h), QPointF(f, h - f))
        p.drawLine(QPointF(w, h), QPointF(w - f, h - f))

        p.setPen(QPen(QColor(22, 13, 7, 210), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(f, f, w - 2 * f, h - 2 * f))

        # Warm overhead rim highlight along the top inner bevel of the bottom rail.
        p.setPen(QPen(QColor(222, 176, 130, 85), 1.2))
        p.drawLine(QPointF(f + 1, h - f + 1), QPointF(w - f - 1, h - f + 1))

    def _paint_chalk_ledge(self, p: QPainter, size: QSize, w: float, h: float) -> None:
        f, ledge_h = self._frame_metrics(size)
        tray_left = f + w * 0.03
        tray_right = w - f - w * 0.03
        tray_w = tray_right - tray_left
        tray_top = h - f - ledge_h * 0.72
        tray_rect = QRectF(tray_left, tray_top, tray_w, ledge_h)

        # Soft shadow directly beneath the projecting chalk ledge.
        under_sh = QLinearGradient(0, tray_rect.bottom(), 0, tray_rect.bottom() + ledge_h * 0.55)
        under_sh.setColorAt(0.0, QColor(0, 0, 0, 135))
        under_sh.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(tray_left + 4, tray_rect.bottom(), tray_w - 8, ledge_h * 0.55), under_sh)

        # Back shadow cast onto the slate behind the tray objects.
        back_sh = QLinearGradient(0, tray_top - 10, 0, tray_top)
        back_sh.setColorAt(0.0, QColor(0, 0, 0, 0))
        back_sh.setColorAt(1.0, QColor(0, 0, 0, 75))
        p.fillRect(QRectF(tray_left, tray_top - 10, tray_w, 10), back_sh)

        # Chalk pieces and eraser sit ON the tray surface, drawn before the front lip overlaps their base.
        self._paint_chalk_pieces(p, tray_left, tray_top, tray_w, ledge_h)
        self._paint_eraser(p, tray_left, tray_top, tray_w, ledge_h)

        # Wooden tray body (lit upper bevel + darker front face).
        tray_grad = QLinearGradient(0, tray_top, 0, tray_rect.bottom())
        tray_grad.setColorAt(0.0, QColor("#A6754B"))
        tray_grad.setColorAt(0.22, QColor("#7E5434"))
        tray_grad.setColorAt(0.68, QColor("#5D3B22"))
        tray_grad.setColorAt(1.0, QColor("#392212"))
        p.setPen(QPen(QColor(34, 19, 9, 190), 1.1))
        p.setBrush(tray_grad)
        p.drawRoundedRect(tray_rect, 3.0, 3.0)

        # Faint chalk dust along the top lip of the ledge.
        dust = QLinearGradient(tray_left, 0, tray_right, 0)
        dust.setColorAt(0.0, QColor(240, 240, 232, 0))
        dust.setColorAt(0.28, QColor(240, 240, 232, 34))
        dust.setColorAt(0.55, QColor(240, 240, 232, 20))
        dust.setColorAt(0.76, QColor(240, 240, 232, 42))
        dust.setColorAt(1.0, QColor(240, 240, 232, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dust)
        p.drawRect(QRectF(tray_left + 8, tray_top + 1.0, tray_w - 16, 3.5))

    def _paint_chalk_pieces(
        self, p: QPainter, tray_left: float, tray_top: float, tray_w: float, ledge_h: float
    ) -> None:
        unit = max(14.0, ledge_h * 0.62)
        pieces = [
            # (x_fraction, length_mult, thickness_mult, angle_deg, light_hex, dark_hex)
            (0.21, 3.4, 0.56, -2.5, "#F6F5EE", "#C9C8BE"),
            (0.285, 1.7, 0.52, 4.0, "#EFECE2", "#BDBAB0"),
            (0.36, 2.8, 0.54, -1.2, "#F8E59B", "#CBB66C"),
            (0.64, 2.5, 0.53, 2.2, "#A6D6F4", "#78A7C7"),
            (0.695, 1.4, 0.50, -5.0, "#F3B0B0", "#C58383"),
        ]
        for x_frac, len_m, thick_m, angle, c_hi, c_lo in pieces:
            cx = tray_left + tray_w * x_frac
            length = unit * len_m
            thick = unit * thick_m
            cy = tray_top - thick * 0.30

            p.save()
            p.translate(cx, cy)
            p.rotate(angle)
            # Soft contact shadow on the tray.
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 85))
            p.drawRoundedRect(QRectF(-length * 0.5 + 1, thick * 0.20, length, thick * 0.55), 2.0, 2.0)

            grad = QLinearGradient(0, -thick * 0.5, 0, thick * 0.5)
            grad.setColorAt(0.0, QColor(c_hi))
            grad.setColorAt(0.65, QColor(c_hi).darker(108))
            grad.setColorAt(1.0, QColor(c_lo))
            p.setBrush(grad)
            p.setPen(QPen(QColor(40, 38, 34, 65), 0.7))
            p.drawRoundedRect(QRectF(-length * 0.5, -thick * 0.5, length, thick), 2.2, 2.2)

            # Flat chalk end highlight.
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 90))
            p.drawRect(QRectF(-length * 0.5 + 1.5, -thick * 0.42, length - 3.0, thick * 0.24))
            p.restore()

    def _paint_eraser(
        self, p: QPainter, tray_left: float, tray_top: float, tray_w: float, ledge_h: float
    ) -> None:
        ew = max(72.0, ledge_h * 4.1)
        eh = max(24.0, ledge_h * 1.25)
        ex = tray_left + tray_w * 0.79
        ey = tray_top - eh * 0.86

        # Contact shadow behind and beneath the eraser.
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 105))
        p.drawRoundedRect(QRectF(ex + 3, ey + eh * 0.55, ew + 2, eh * 0.55), 3.0, 3.0)

        # Felt lower pad with chalk-dusted bottom strips.
        felt_h = eh * 0.48
        felt_rect = QRectF(ex, ey + eh - felt_h, ew, felt_h)
        felt_grad = QLinearGradient(0, felt_rect.top(), 0, felt_rect.bottom())
        felt_grad.setColorAt(0.0, QColor("#3E3D3A"))
        felt_grad.setColorAt(0.55, QColor("#575852"))
        felt_grad.setColorAt(1.0, QColor("#989E94"))
        p.setBrush(felt_grad)
        p.setPen(QPen(QColor(24, 24, 22, 160), 0.9))
        p.drawRoundedRect(felt_rect, 2.0, 2.0)

        # Vertical felt lamination lines.
        p.setPen(QPen(QColor(28, 28, 26, 90), 0.8))
        for i in range(1, 5):
            lx = ex + ew * i / 5.0
            p.drawLine(QPointF(lx, felt_rect.top() + 1), QPointF(lx, felt_rect.bottom() - 1))

        # Wooden top handle block.
        wood_h = eh * 0.56
        wood_rect = QRectF(ex - 1.5, ey, ew + 3.0, wood_h)
        wood_grad = QLinearGradient(0, wood_rect.top(), 0, wood_rect.bottom())
        wood_grad.setColorAt(0.0, QColor("#BC8B5B"))
        wood_grad.setColorAt(0.35, QColor("#9A6A3E"))
        wood_grad.setColorAt(1.0, QColor("#694323"))
        p.setBrush(wood_grad)
        p.setPen(QPen(QColor(46, 28, 14, 180), 1.0))
        p.drawRoundedRect(wood_rect, 3.5, 3.5)

        # Soft highlight along the curved wood top.
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 236, 204, 70))
        p.drawRoundedRect(QRectF(ex + 3, ey + 2.0, ew - 6, wood_h * 0.26), 1.5, 1.5)

    def _mote_state(self, size: QSize, t: float) -> list[tuple[float, float, float, int]]:
        w = float(size.width())
        h = float(size.height())
        travel = h * 0.36
        out: list[tuple[float, float, float, int]] = []
        for x_frac, y_start, speed, sway_amp, sway_freq, phase, radius in self._motes:
            # Smoothly loop each dust speck and fade alpha to 0 at both endpoints.
            cycle = (t * speed + phase / math.tau) % 1.0
            fade = math.sin(cycle * math.pi)
            alpha = int(round(36 * fade))
            if alpha <= 1:
                continue
            x = w * x_frac + math.sin(t * sway_freq + phase) * sway_amp
            y = h * y_start + cycle * travel
            out.append((x, y, radius, alpha))
        return out

    def live_areas(self, size: QSize, t: float) -> list[QRectF]:
        rects: list[QRectF] = []
        for x, y, radius, _ in self._mote_state(size, t):
            pad = radius + 2.5
            rects.append(QRectF(x - pad, y - pad, pad * 2.0, pad * 2.0))
        return rects

    def paint_live(self, p: QPainter, size: QSize, t: float) -> None:
        motes = self._mote_state(size, t)
        if not motes:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        for x, y, radius, alpha in motes:
            p.setBrush(QColor(252, 248, 232, alpha))
            p.drawEllipse(QPointF(x, y), radius, radius)
        p.restore()

    def paint_entrance(self, p: QPainter, size: QSize, picture: QImage, t: float) -> None:
        t = _clamp01(t)
        if t <= 0.0:
            return
        w = float(size.width())
        h = float(size.height())
        if t >= 1.0:
            p.drawImage(QRectF(0, 0, w, h), picture)
            return

        # Heavy drop to the rail stop around t=0.84, then a small damped upward rebound to settle.
        if t < 0.84:
            u = t / 0.84
            # Ease-out-cubic with gravity feel.
            progress = 1.0 - (1.0 - u) ** 3
            y_offset = -h * (1.0 - progress)
        else:
            u = (t - 0.84) / 0.16
            # Small upward bounce off the bottom stop, never leaving a top gap.
            bounce = math.sin(u * math.pi) * (1.0 - u) * 0.016 * h
            y_offset = -bounce

        p.save()
        p.drawImage(QRectF(0.0, y_offset, w, h), picture)

        # Cast a weighty shadow underneath the descending bottom edge while in motion.
        bottom_y = y_offset + h
        if 0.0 < bottom_y < h:
            sh_h = min(34.0, h - bottom_y)
            sh_alpha = int(120 * (1.0 - t))
            grad = QLinearGradient(0, bottom_y, 0, bottom_y + sh_h)
            grad.setColorAt(0.0, QColor(0, 0, 0, sh_alpha))
            grad.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.fillRect(QRectF(0, bottom_y, w, sh_h), grad)
        p.restore()


class NotebookWorld(World):
    name = "notebook"
    dark = False
    texture = "pencil"
    inks = {
        "main": "#2B2D33",
        "quiet": "#6E6C64",
        "red": "#B83232",
        "orange": "#B85A18",
        "yellow": "#8F6A08",
        "green": "#256D3B",
        "blue": "#1E5499",
        "purple": "#693894",
    }

    def _layout_metrics(self, size: QSize) -> tuple[float, float, float, float]:
        w = float(size.width())
        h = float(size.height())
        margin_x = max(84.0, w * 0.112)
        top_y = max(62.0, h * 0.105)
        line_step = max(28.0, h * 0.039)
        curl = max(56.0, min(w, h) * 0.095)
        return margin_x, top_y, line_step, curl

    def safe_area(self, size: QSize) -> QRectF:
        w = float(size.width())
        h = float(size.height())
        margin_x, top_y, _, curl = self._layout_metrics(size)
        left = margin_x + max(18.0, w * 0.018)
        top = top_y + max(12.0, h * 0.015)
        right = w - max(42.0, curl * 0.85)
        bottom = h - max(48.0, curl * 0.95)
        return QRectF(left, top, max(1.0, right - left), max(1.0, bottom - top))

    def background(self, size: QSize, scale: float) -> QImage:
        w = float(size.width())
        h = float(size.height())
        img = _new_canvas(size, scale, QColor("#F7F3E8"))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        self._paint_paper_base(p, w, h)
        self._paint_rules_and_margin(p, size, w, h)
        self._paint_punched_holes(p, size, w, h)
        self._paint_page_curl(p, size, w, h)

        p.end()
        return img

    def _paint_paper_base(self, p: QPainter, w: float, h: float) -> None:
        # Warm directional illumination across cotton paper.
        paper_grad = QRadialGradient(w * 0.42, h * 0.34, max(w, h) * 0.82)
        paper_grad.setColorAt(0.0, QColor("#FAF7EE"))
        paper_grad.setColorAt(0.62, QColor("#F6F1E5"))
        paper_grad.setColorAt(1.0, QColor("#ECE5D5"))
        p.fillRect(QRectF(0, 0, w, h), paper_grad)

        # Two coprime fiber grain tiles give paper tooth without distracting from writing.
        fine_grain = _make_grain_tile(503, 127, (195, 185, 165), spread=70, alpha=13)
        soft_fiber = _make_grain_tile(509, 173, (220, 210, 190), spread=55, alpha=12)
        p.fillRect(QRectF(0, 0, w, h), QBrush(fine_grain))
        p.save()
        p.scale(1.8, 1.35)
        p.fillRect(QRectF(0, 0, w / 1.8 + 2, h / 1.35 + 2), QBrush(soft_fiber))
        p.restore()

        # Subtle natural cotton flecks, kept sparse and faint.
        rng = random.Random(7701)
        p.setPen(Qt.PenStyle.NoPen)
        for _ in range(95):
            fx = rng.uniform(0.0, w)
            fy = rng.uniform(0.0, h)
            p.setBrush(QColor(145, 132, 110, rng.randint(10, 22)))
            p.drawEllipse(QPointF(fx, fy), rng.uniform(0.5, 1.1), rng.uniform(0.4, 0.9))

        # Soft spine shadow along the left edge suggesting an open notebook binding.
        spine = QLinearGradient(0, 0, max(36.0, w * 0.042), 0)
        spine.setColorAt(0.0, QColor(85, 75, 58, 68))
        spine.setColorAt(0.32, QColor(105, 94, 74, 26))
        spine.setColorAt(1.0, QColor(105, 94, 74, 0))
        p.fillRect(QRectF(0, 0, max(36.0, w * 0.042), h), spine)

        # Gentle page-edge shadow at the far right and bottom edges.
        right_edge = QLinearGradient(w - 14.0, 0, w, 0)
        right_edge.setColorAt(0.0, QColor(115, 102, 82, 0))
        right_edge.setColorAt(1.0, QColor(115, 102, 82, 34))
        p.fillRect(QRectF(w - 14.0, 0, 14.0, h), right_edge)

        bot_edge = QLinearGradient(0, h - 14.0, 0, h)
        bot_edge.setColorAt(0.0, QColor(115, 102, 82, 0))
        bot_edge.setColorAt(1.0, QColor(115, 102, 82, 34))
        p.fillRect(QRectF(0, h - 14.0, w, 14.0), bot_edge)

    def _paint_rules_and_margin(self, p: QPainter, size: QSize, w: float, h: float) -> None:
        margin_x, top_y, line_step, _ = self._layout_metrics(size)

        # Light blue horizontal ruled lines below the top header space.
        p.setPen(QPen(QColor(135, 178, 212, 128), 1.1))
        y = top_y
        while y < h - 12.0:
            p.drawLine(QPointF(0.0, y), QPointF(w, y))
            y += line_step

        # Classic slightly stronger header accent just above the first line.
        p.setPen(QPen(QColor(135, 178, 212, 72), 0.9))
        p.drawLine(QPointF(0.0, top_y - 3.0), QPointF(w, top_y - 3.0))

        # Red vertical margin line (primary + whisper-thin classic double hairline).
        p.setPen(QPen(QColor(214, 118, 118, 155), 1.35))
        p.drawLine(QPointF(margin_x, 0.0), QPointF(margin_x, h))
        p.setPen(QPen(QColor(214, 118, 118, 72), 0.8))
        p.drawLine(QPointF(margin_x + 3.5, 0.0), QPointF(margin_x + 3.5, h))

    def _paint_punched_holes(self, p: QPainter, size: QSize, w: float, h: float) -> None:
        margin_x, _, _, _ = self._layout_metrics(size)
        hole_x = margin_x * 0.44
        hole_r = max(8.5, min(w, h) * 0.0135)
        hole_ys = (h * 0.175, h * 0.50, h * 0.825)

        for hy in hole_ys:
            center = QPointF(hole_x, hy)

            # Faint embossed punch-press ring around the hole.
            p.setPen(QPen(QColor(168, 158, 138, 55), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(center, hole_r + 2.2, hole_r + 2.2)

            # Recessed interior simulating the dark desk/binder surface underneath.
            hole_grad = QRadialGradient(hole_x + hole_r * 0.25, hy + hole_r * 0.25, hole_r * 1.15)
            hole_grad.setColorAt(0.0, QColor("#7E766A"))
            hole_grad.setColorAt(0.62, QColor("#565047"))
            hole_grad.setColorAt(1.0, QColor("#36322C"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(hole_grad)
            p.drawEllipse(center, hole_r, hole_r)

            # Inner top-left cast shadow showing paper thickness.
            p.save()
            hole_clip = QPainterPath()
            hole_clip.addEllipse(center, hole_r, hole_r)
            p.setClipPath(hole_clip)
            p.setPen(QPen(QColor(28, 24, 20, 120), 2.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(hole_x + 1.4, hy + 1.4), hole_r, hole_r)
            p.restore()

            # Subtle light catch on the lower-right rim of the punched paper edge.
            p.setPen(QPen(QColor(255, 253, 248, 175), 1.1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(
                QRectF(hole_x - hole_r, hy - hole_r, hole_r * 2, hole_r * 2),
                -75 * 16,
                115 * 16,
            )

    def _paint_page_curl(self, p: QPainter, size: QSize, w: float, h: float) -> None:
        _, _, _, curl = self._layout_metrics(size)
        # Curled bottom-right corner revealing stacked pages beneath.
        ax, ay = w - curl * 1.15, h
        bx, by = w, h - curl * 1.02
        tip_x, tip_y = w - curl * 0.72, h - curl * 0.68

        # Exposed underside (next sheet in the notebook).
        under_poly = QPolygonF([QPointF(ax, ay), QPointF(w, h), QPointF(bx, by)])
        under_grad = QLinearGradient(w - curl * 0.58, h - curl * 0.58, w, h)
        under_grad.setColorAt(0.0, QColor("#C4B9A5"))
        under_grad.setColorAt(0.35, QColor("#DDD4C2"))
        under_grad.setColorAt(1.0, QColor("#EFE8D8"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(under_grad)
        p.drawPolygon(under_poly)

        # Subtle stacked sheet edges peeking near the bottom-right corner.
        p.setPen(QPen(QColor(145, 134, 116, 105), 0.85))
        p.drawLine(QPointF(ax + 10, h - 3.5), QPointF(w - 3.5, by + 10))
        p.drawLine(QPointF(ax + 18, h - 1.5), QPointF(w - 1.5, by + 18))

        # Wide soft shadow cast onto the page to the upper-left of the lifted curl.
        sh_rad = curl * 0.95
        sh_grad = QRadialGradient(tip_x + curl * 0.06, tip_y + curl * 0.08, sh_rad)
        sh_grad.setColorAt(0.0, QColor(74, 64, 48, 64))
        sh_grad.setColorAt(0.52, QColor(74, 64, 48, 22))
        sh_grad.setColorAt(1.0, QColor(74, 64, 48, 0))
        p.save()
        outside = QPainterPath()
        outside.addRect(QRectF(0, 0, w, h))
        under_path = QPainterPath()
        under_path.addPolygon(under_poly)
        p.setClipPath(outside.subtracted(under_path))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sh_grad)
        p.drawEllipse(QPointF(tip_x, tip_y), sh_rad, sh_rad)
        p.restore()

        # Natural convex curled-back corner flap.
        flap = QPainterPath(QPointF(ax, ay))
        flap.quadTo(QPointF(ax + curl * 0.16, h - curl * 0.44), QPointF(tip_x, tip_y))
        flap.quadTo(QPointF(w - curl * 0.44, by + curl * 0.14), QPointF(bx, by))
        flap.quadTo(QPointF(w - curl * 0.48, h - curl * 0.44), QPointF(ax, ay))
        flap.closeSubpath()

        flap_grad = QLinearGradient(tip_x, tip_y, w - curl * 0.28, h - curl * 0.28)
        flap_grad.setColorAt(0.0, QColor("#E4DBCA"))
        flap_grad.setColorAt(0.35, QColor("#FBF8EF"))
        flap_grad.setColorAt(0.75, QColor("#EFE7D6"))
        flap_grad.setColorAt(1.0, QColor("#D6CCB8"))
        p.setBrush(flap_grad)
        p.setPen(QPen(QColor(156, 144, 124, 115), 0.85))
        p.drawPath(flap)

    def live_areas(self, size: QSize, t: float) -> list[QRectF]:
        return []

    def paint_live(self, p: QPainter, size: QSize, t: float) -> None:
        return

    def paint_entrance(self, p: QPainter, size: QSize, picture: QImage, t: float) -> None:
        t = _clamp01(t)
        if t <= 0.0:
            return
        w = float(size.width())
        h = float(size.height())
        if t >= 1.0:
            p.drawImage(QRectF(0, 0, w, h), picture)
            return

        # Smooth page turn sweeping from right to left with a lifted paper crease strip.
        e = 1.0 - (1.0 - t) ** 3
        fold_x = w * (1.0 - e)
        # Slight diagonal tilt makes the sweep feel like turning a physical corner.
        slant = min(w * 0.07, 72.0) * math.sin(e * math.pi)
        top_x = max(0.0, fold_x - slant * 0.45)
        bot_x = min(w, fold_x + slant * 0.55)

        p.save()
        reveal = QPainterPath(QPointF(top_x, 0.0))
        reveal.lineTo(QPointF(w, 0.0))
        reveal.lineTo(QPointF(w, h))
        reveal.lineTo(QPointF(bot_x, h))
        reveal.closeSubpath()
        p.setClipPath(reveal)
        p.drawImage(QRectF(0, 0, w, h), picture)
        p.restore()

        # Soft crease highlight and cast shadow travelling along the turning edge.
        edge_strength = math.sin(t * math.pi)
        leaf_w = max(12.0, w * 0.065 * edge_strength)
        shadow_w = max(10.0, w * 0.045 * edge_strength)

        p.save()
        # Shadow falling onto the background just ahead (left) of the turning leaf.
        sh_poly = QPolygonF([
            QPointF(top_x - leaf_w - shadow_w, 0.0),
            QPointF(top_x - leaf_w, 0.0),
            QPointF(bot_x - leaf_w, h),
            QPointF(bot_x - leaf_w - shadow_w, h),
        ])
        sh_grad = QLinearGradient(fold_x - leaf_w - shadow_w, 0, fold_x - leaf_w, 0)
        sh_grad.setColorAt(0.0, QColor(35, 30, 22, 0))
        sh_grad.setColorAt(1.0, QColor(35, 30, 22, int(95 * edge_strength)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sh_grad)
        p.drawPolygon(sh_poly)

        # Back side of the curling notebook leaf.
        leaf_poly = QPolygonF([
            QPointF(top_x - leaf_w, 0.0),
            QPointF(top_x, 0.0),
            QPointF(bot_x, h),
            QPointF(bot_x - leaf_w, h),
        ])
        leaf_grad = QLinearGradient(fold_x - leaf_w, 0, fold_x, 0)
        leaf_grad.setColorAt(0.0, QColor(218, 210, 194, int(235 * edge_strength)))
        leaf_grad.setColorAt(0.38, QColor(250, 246, 236, int(245 * edge_strength)))
        leaf_grad.setColorAt(0.84, QColor(225, 217, 200, int(240 * edge_strength)))
        leaf_grad.setColorAt(1.0, QColor(175, 166, 148, int(220 * edge_strength)))
        p.setBrush(leaf_grad)
        p.drawPolygon(leaf_poly)

        # Narrow shadow right inside the newly revealed page along the fold.
        in_w = max(8.0, w * 0.025 * edge_strength)
        in_poly = QPolygonF([
            QPointF(top_x, 0.0),
            QPointF(top_x + in_w, 0.0),
            QPointF(bot_x + in_w, h),
            QPointF(bot_x, h),
        ])
        in_grad = QLinearGradient(fold_x, 0, fold_x + in_w, 0)
        in_grad.setColorAt(0.0, QColor(65, 56, 44, int(75 * edge_strength)))
        in_grad.setColorAt(1.0, QColor(65, 56, 44, 0))
        p.setBrush(in_grad)
        p.drawPolygon(in_poly)
        p.restore()


class SpaceWorld(World):
    name = "space"
    dark = True
    texture = "glow"
    inks = {
        "main": "#EEF3FF",
        "quiet": "#93A5C9",
        "red": "#FF8599",
        "orange": "#FFB578",
        "yellow": "#FFE885",
        "green": "#7EE8B8",
        "blue": "#7CCBFF",
        "purple": "#C9A0FF",
    }

    def __init__(self) -> None:
        # Deterministic twinkle stars matching coordinates also drawn in the background.
        rng = random.Random(8842)
        self._twinklers: list[tuple[float, float, float, float, float, QColor]] = []
        tints = (
            QColor(235, 243, 255),
            QColor(205, 224, 255),
            QColor(255, 244, 220),
            QColor(224, 214, 255),
        )
        attempts = 0
        while len(self._twinklers) < 22 and attempts < 400:
            attempts += 1
            xf = rng.uniform(0.03, 0.96)
            yf = rng.uniform(0.04, 0.94)
            # Keep twinkling mostly outside the inner writing core and away from the corner planet.
            if (0.20 < xf < 0.80 and 0.20 < yf < 0.80) or (xf > 0.78 and yf > 0.72):
                continue
            radius = rng.uniform(1.6, 2.8)
            period = rng.uniform(3.6, 7.6)
            phase = rng.uniform(0.0, math.tau)
            tint = rng.choice(tints)
            self._twinklers.append((xf, yf, radius, period, phase, tint))

    def _planet_metrics(self, size: QSize) -> tuple[float, float, float]:
        w = float(size.width())
        h = float(size.height())
        radius = min(w, h) * 0.105
        cx = w - radius * 0.85
        cy = h - radius * 0.85
        return cx, cy, radius

    def safe_area(self, size: QSize) -> QRectF:
        w = float(size.width())
        h = float(size.height())
        cx, _, radius = self._planet_metrics(size)
        pad_x = max(28.0, w * 0.055)
        pad_y = max(28.0, h * 0.065)
        # Stay clear of the planet and its tilted ring in the bottom-right corner.
        planet_left = cx - radius * 1.48 - 10.0
        right = min(w - pad_x, planet_left)
        bottom = h - pad_y
        return QRectF(pad_x, pad_y, max(1.0, right - pad_x), max(1.0, bottom - pad_y))

    def background(self, size: QSize, scale: float) -> QImage:
        w = float(size.width())
        h = float(size.height())
        img = _new_canvas(size, scale, QColor("#060A15"))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        self._paint_sky_gradient(p, w, h)
        self._paint_milky_band(p, w, h)
        self._paint_stars(p, size, w, h)
        self._paint_planet(p, size)

        p.end()
        return img

    def _paint_sky_gradient(self, p: QPainter, w: float, h: float) -> None:
        sky = QLinearGradient(0.0, 0.0, w * 0.72, h)
        sky.setColorAt(0.0, QColor("#050812"))
        sky.setColorAt(0.45, QColor("#091021"))
        sky.setColorAt(0.82, QColor("#0E172E"))
        sky.setColorAt(1.0, QColor("#131F3B"))
        p.fillRect(QRectF(0, 0, w, h), sky)

        # Very quiet dark-sky dither prevents 8-bit gradient banding.
        dither = _make_grain_tile(907, 127, (120, 140, 185), spread=55, alpha=6)
        p.fillRect(QRectF(0, 0, w, h), QBrush(dither))

    def _paint_milky_band(self, p: QPainter, w: float, h: float) -> None:
        # Compact offscreen buffer creates velvety nebula falloff without hard circles.
        lw, lh = 220, 124
        layer = QImage(lw, lh, QImage.Format.Format_ARGB32_Premultiplied)
        layer.fill(Qt.GlobalColor.transparent)
        lp = QPainter(layer)
        lp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rng = random.Random(6621)

        x0, y0 = -lw * 0.05, lh * 0.92
        x1, y1 = lw * 0.96, lh * 0.04
        palette = (
            QColor(115, 146, 206),
            QColor(138, 124, 186),
            QColor(156, 182, 224),
            QColor(96, 134, 178),
        )
        for _ in range(72):
            u = rng.uniform(0.0, 1.0)
            bx = x0 + (x1 - x0) * u + rng.gauss(0.0, lw * 0.055)
            by = y0 + (y1 - y0) * u + rng.gauss(0.0, lh * 0.055)
            rad = rng.uniform(lh * 0.16, lh * 0.34)
            in_middle = (lw * 0.18 < bx < lw * 0.82) and (lh * 0.18 < by < lh * 0.82)
            alpha = rng.randint(4, 9) if in_middle else rng.randint(6, 13)
            col = rng.choice(palette)
            grad = QRadialGradient(bx, by, rad)
            grad.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(), alpha))
            grad.setColorAt(0.55, QColor(col.red(), col.green(), col.blue(), alpha // 2))
            grad.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
            lp.fillRect(QRectF(bx - rad, by - rad, rad * 2, rad * 2), grad)

        # Soft dark dust lanes breaking up the milky band naturally.
        for _ in range(20):
            u = rng.uniform(0.08, 0.92)
            bx = x0 + (x1 - x0) * u + rng.gauss(0.0, lw * 0.025)
            by = y0 + (y1 - y0) * u + rng.gauss(0.0, lh * 0.025)
            rad = rng.uniform(lh * 0.07, lh * 0.16)
            grad = QRadialGradient(bx, by, rad)
            grad.setColorAt(0.0, QColor(5, 8, 18, rng.randint(16, 28)))
            grad.setColorAt(1.0, QColor(5, 8, 18, 0))
            lp.fillRect(QRectF(bx - rad, by - rad, rad * 2, rad * 2), grad)

        lp.end()
        p.drawImage(QRectF(0, 0, w, h), layer)

    def _paint_stars(self, p: QPainter, size: QSize, w: float, h: float) -> None:
        rng = random.Random(5182)
        star_colors = (
            QColor(236, 243, 255),
            QColor(202, 223, 255),
            QColor(255, 245, 224),
            QColor(255, 224, 186),
            QColor(218, 208, 255),
        )
        p.setPen(Qt.PenStyle.NoPen)

        # Fine pinpoint dust stars clustered loosely along the milky band.
        for _ in range(210):
            u = rng.uniform(0.0, 1.0)
            sx = (-0.05 + 1.01 * u) * w + rng.gauss(0.0, w * 0.075)
            sy = (0.92 - 0.88 * u) * h + rng.gauss(0.0, h * 0.095)
            if not (0.0 <= sx <= w and 0.0 <= sy <= h):
                continue
            in_mid = (0.14 * w < sx < 0.86 * w) and (0.14 * h < sy < 0.86 * h)
            alpha = rng.randint(38, 95) if in_mid else rng.randint(55, 130)
            col = rng.choice(star_colors)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), alpha))
            r = rng.uniform(0.55, 1.05)
            p.drawEllipse(QPointF(sx, sy), r, r)

        # Background sky stars across the whole sky.
        for _ in range(240):
            sx = rng.uniform(0.0, w)
            sy = rng.uniform(0.0, h)
            in_mid = (0.14 * w < sx < 0.86 * w) and (0.14 * h < sy < 0.86 * h)
            if in_mid:
                r = rng.uniform(0.6, 1.25)
                alpha = rng.randint(45, 125)
            else:
                r = rng.uniform(0.7, 1.75)
                alpha = rng.randint(70, 195)
            col = rng.choice(star_colors)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), alpha))
            p.drawEllipse(QPointF(sx, sy), r, r)

        # A handful of brighter stars with quiet halos (mostly framing the edges).
        for _ in range(18):
            sx = rng.uniform(0.03 * w, 0.97 * w)
            sy = rng.uniform(0.04 * h, 0.96 * h)
            if 0.16 * w < sx < 0.84 * w and 0.16 * h < sy < 0.84 * h:
                continue
            col = rng.choice(star_colors)
            core_r = rng.uniform(1.4, 2.2)
            halo_r = core_r * 4.5
            halo = QRadialGradient(sx, sy, halo_r)
            halo.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(), 120))
            halo.setColorAt(0.45, QColor(col.red(), col.green(), col.blue(), 34))
            halo.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
            p.setBrush(halo)
            p.drawEllipse(QPointF(sx, sy), halo_r, halo_r)

            p.setBrush(QColor(250, 252, 255, 220))
            p.drawEllipse(QPointF(sx, sy), core_r, core_r)

        # Draw base cores for the live twinkling stars so they anchor seamlessly into the sky.
        for xf, yf, radius, _, _, tint in self._twinklers:
            sx = xf * w
            sy = yf * h
            p.setBrush(QColor(tint.red(), tint.green(), tint.blue(), 150))
            p.drawEllipse(QPointF(sx, sy), radius * 0.62, radius * 0.62)

    def _paint_planet(self, p: QPainter, size: QSize) -> None:
        cx, cy, r = self._planet_metrics(size)

        # Subtle outer atmospheric glow centered on its own fill rect so it fades seamlessly to zero.
        glow_x = cx - r * 0.18
        glow_y = cy - r * 0.18
        glow_r = r * 1.95
        atmo = QRadialGradient(glow_x, glow_y, glow_r)
        atmo.setColorAt(0.0, QColor(126, 174, 236, 46))
        atmo.setColorAt(0.45, QColor(92, 134, 206, 22))
        atmo.setColorAt(0.78, QColor(64, 96, 168, 6))
        atmo.setColorAt(1.0, QColor(64, 96, 168, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(atmo)
        p.drawEllipse(QPointF(glow_x, glow_y), glow_r, glow_r)

        # Back half of a delicate translucent planetary ring.
        self._paint_planet_ring(p, cx, cy, r, front=False)

        # Planet sphere clipped for cloud bands and soft crescent terminator shading.
        p.save()
        sphere = QPainterPath()
        sphere.addEllipse(QPointF(cx, cy), r, r)
        p.setClipPath(sphere)

        body = QRadialGradient(cx - r * 0.42, cy - r * 0.42, r * 1.55)
        body.setColorAt(0.0, QColor("#A6C4E8"))
        body.setColorAt(0.32, QColor("#6689BC"))
        body.setColorAt(0.66, QColor("#2D436D"))
        body.setColorAt(0.88, QColor("#15203A"))
        body.setColorAt(1.0, QColor("#0C1224"))
        p.setBrush(body)
        p.drawEllipse(QPointF(cx, cy), r, r)

        # Soft atmospheric cloud bands rotated slightly to match the ring plane.
        p.save()
        p.translate(cx, cy)
        p.rotate(-19.0)
        bands = [
            (-0.56, 0.14, QColor(196, 218, 245, 32)),
            (-0.24, 0.18, QColor(166, 194, 232, 26)),
            (0.06, 0.15, QColor(214, 198, 232, 22)),
            (0.34, 0.20, QColor(124, 152, 204, 24)),
        ]
        for y_off, band_h, col in bands:
            p.setBrush(col)
            p.drawRoundedRect(QRectF(-r * 1.2, y_off * r, r * 2.4, band_h * r), band_h * r * 0.4, band_h * r * 0.4)
        p.restore()

        # Deep shadow terminator on the lower-right side for serene crescent volume.
        term = QRadialGradient(cx + r * 0.46, cy + r * 0.48, r * 1.22)
        term.setColorAt(0.0, QColor(7, 11, 22, 220))
        term.setColorAt(0.55, QColor(9, 14, 28, 145))
        term.setColorAt(1.0, QColor(9, 14, 28, 0))
        p.setBrush(term)
        p.drawEllipse(QPointF(cx, cy), r, r)

        # Soft lit rim light along the upper-left limb.
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(198, 226, 255, 105), max(1.8, r * 0.028)))
        p.drawArc(QRectF(cx - r + 1, cy - r + 1, (r - 1) * 2, (r - 1) * 2), 80 * 16, 115 * 16)
        p.restore()

        # Front half of the planetary ring crossing in front of the sphere.
        self._paint_planet_ring(p, cx, cy, r, front=True)

    def _paint_planet_ring(self, p: QPainter, cx: float, cy: float, r: float, front: bool) -> None:
        rx = r * 1.56
        ry = r * 0.34
        p.save()
        p.translate(cx, cy)
        p.rotate(-19.0)
        # Clip to upper half for back arc, lower half for front arc.
        clip_rect = QRectF(-rx - 8, 0.0 if front else -ry - 8, (rx + 8) * 2, ry + 8)
        p.setClipRect(clip_rect)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # Outer pale ice ring and narrower inner dusty ring.
        ring_grad = QLinearGradient(-rx, 0, rx, 0)
        ring_grad.setColorAt(0.0, QColor(186, 212, 245, 78 if front else 55))
        ring_grad.setColorAt(0.45, QColor(168, 192, 228, 56 if front else 38))
        ring_grad.setColorAt(0.85, QColor(92, 116, 162, 24))
        ring_grad.setColorAt(1.0, QColor(62, 82, 126, 12))
        p.setPen(QPen(ring_grad, max(2.2, r * 0.075)))
        p.drawEllipse(QPointF(0, 0), rx * 0.94, ry * 0.94)

        p.setPen(QPen(QColor(210, 228, 255, 42 if front else 28), max(1.0, r * 0.025)))
        p.drawEllipse(QPointF(0, 0), rx * 0.80, ry * 0.80)
        p.restore()

    def _twinkle_state(self, size: QSize, t: float) -> list[tuple[float, float, float, float, QColor]]:
        w = float(size.width())
        h = float(size.height())
        out: list[tuple[float, float, float, float, QColor]] = []
        for xf, yf, radius, period, phase, tint in self._twinklers:
            pulse = 0.5 + 0.5 * math.sin((t * math.tau / period) + phase)
            # Gentle easing keeps most of the twinkle quiet and slow.
            glow = pulse * pulse
            if glow < 0.05:
                continue
            out.append((xf * w, yf * h, radius, glow, tint))
        return out

    def live_areas(self, size: QSize, t: float) -> list[QRectF]:
        rects: list[QRectF] = []
        for x, y, radius, _, _ in self._twinkle_state(size, t):
            reach = radius * 3.0 + 2.0
            rects.append(QRectF(x - reach, y - reach, reach * 2.0, reach * 2.0))
        return rects

    def paint_live(self, p: QPainter, size: QSize, t: float) -> None:
        stars = self._twinkle_state(size, t)
        if not stars:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for x, y, radius, glow, tint in stars:
            halo_r = radius * 2.4
            halo_a = int(52 * glow)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(tint.red(), tint.green(), tint.blue(), halo_a))
            p.drawEllipse(QPointF(x, y), halo_r, halo_r)

            # Delicate cross glint at peak brightness.
            arm = radius * (1.2 + 1.4 * glow)
            p.setPen(QPen(QColor(tint.red(), tint.green(), tint.blue(), int(95 * glow)), 0.9))
            p.drawLine(QPointF(x - arm, y), QPointF(x + arm, y))
            p.drawLine(QPointF(x, y - arm), QPointF(x, y + arm))

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, int(140 * glow)))
            p.drawEllipse(QPointF(x, y), radius * 0.55, radius * 0.55)
        p.restore()

    def paint_entrance(self, p: QPainter, size: QSize, picture: QImage, t: float) -> None:
        t = _clamp01(t)
        if t <= 0.0:
            return
        w = float(size.width())
        h = float(size.height())
        if t >= 1.0:
            p.drawImage(QRectF(0, 0, w, h), picture)
            return

        # Eye-shaped almond aperture expanding from the center until it clears all four corners.
        e = t * t * (3.0 - 2.0 * t)
        cx = w * 0.5
        cy = h * 0.5
        rx = w * (0.28 + 1.05 * e)
        ry = h * 1.45 * (e ** 1.55)

        eye = QPainterPath(QPointF(cx - rx, cy))
        eye.cubicTo(
            QPointF(cx - rx * 0.48, cy - ry),
            QPointF(cx + rx * 0.48, cy - ry),
            QPointF(cx + rx, cy),
        )
        eye.cubicTo(
            QPointF(cx + rx * 0.48, cy + ry),
            QPointF(cx - rx * 0.48, cy + ry),
            QPointF(cx - rx, cy),
        )
        eye.closeSubpath()

        p.save()
        if t < 0.12:
            p.setOpacity(t / 0.12)
        p.setClipPath(eye)
        p.drawImage(QRectF(0, 0, w, h), picture)

        # Soft starlight rim along the opening eyelids that dissolves near t=1.
        rim_alpha = int(115 * math.sin(t * math.pi))
        if rim_alpha > 2:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(QPen(QColor(150, 190, 255, rim_alpha), 3.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(eye)
        p.restore()


WORLDS: dict[str, World] = {
    "blackboard": BlackboardWorld(),
    "notebook": NotebookWorld(),
    "space": SpaceWorld(),
}


class _WorldDemoWidget(QWidget):
    _ORDER = ("blackboard", "notebook", "space")
    _ENTRANCE_SECONDS = 0.65

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Penny Worlds Demo")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self._world: World = WORLDS["blackboard"]
        self._picture: QImage | None = None
        self._prev_picture: QImage | None = None
        self._cached_key: tuple[str, int, int, float] | None = None
        self._start_time = time.perf_counter()
        self._enter_start = self._start_time
        self._entering = True
        self._last_live_rects: list[QRectF] = []

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

    def _ensure_picture(self) -> QImage:
        dpr = float(self.devicePixelRatioF() or 1.0)
        key = (self._world.name, self.width(), self.height(), dpr)
        if self._picture is None or self._cached_key != key:
            self._picture = self._world.background(self.size(), dpr)
            self._cached_key = key
        return self._picture

    def _switch_world(self, name: str) -> None:
        if self._picture is not None:
            self._prev_picture = self._picture
        self._world = WORLDS[name]
        self._picture = None
        self._cached_key = None
        self._enter_start = time.perf_counter()
        self._entering = True
        self._last_live_rects = []
        self.update()

    def _tick(self) -> None:
        now = time.perf_counter()
        if self._entering:
            if (now - self._enter_start) >= self._ENTRANCE_SECONDS:
                self._entering = False
                self._prev_picture = None
            self.update()
            return

        t = now - self._start_time
        new_rects = self._world.live_areas(self.size(), t)
        dirty = self._last_live_rects + new_rects
        self._last_live_rects = new_rects
        for rect in dirty:
            self.update(rect.toAlignedRect())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close()
        elif key == Qt.Key.Key_1:
            self._switch_world("blackboard")
        elif key == Qt.Key.Key_2:
            self._switch_world("notebook")
        elif key == Qt.Key.Key_3:
            self._switch_world("space")
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        pic = self._ensure_picture()
        now = time.perf_counter()

        if self._entering:
            if self._prev_picture is not None:
                p.drawImage(QRectF(0, 0, self.width(), self.height()), self._prev_picture)
            else:
                p.fillRect(self.rect(), QColor("#000000"))
            progress = _clamp01((now - self._enter_start) / self._ENTRANCE_SECONDS)
            self._world.paint_entrance(p, self.size(), pic, progress)
        else:
            p.drawImage(QRectF(0, 0, self.width(), self.height()), pic)
            self._world.paint_live(p, self.size(), now - self._start_time)
        p.end()


def _export_pngs(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    size = QSize(1600, 900)
    for name, world in WORLDS.items():
        img = world.background(size, 1.0)
        out_path = folder / f"{name}.png"
        if not img.save(str(out_path), "PNG"):
            raise RuntimeError(f"Failed to save {out_path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Penny worlds preview and exporter")
    parser.add_argument("--png", type=Path, help="Write one 1600x900 PNG per world into FOLDER and quit.")
    args = parser.parse_args(argv)

    if args.png is not None:
        # QGuiApplication initializes QtGui without opening any window.
        _app = QGuiApplication.instance() or QGuiApplication(sys.argv)
        _export_pngs(args.png)
        return 0

    app = QApplication.instance() or QApplication(sys.argv)
    widget = _WorldDemoWidget()
    widget.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
