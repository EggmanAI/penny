"""Tests for Step 5: SVG gradients/styles, DPI sharpness at 100/125/150/200%, snapshot_jpeg, and adaptive sizing."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from freefall.cli import FIGURES, _read_request
from penny_board import Board
from penny_figure import Figure
from penny_svg import Reader


@pytest.fixture(scope="module")
def qt_app():
    return QApplication.instance() or QApplication([])


def test_svg_reader_supports_radial_fx_fy_and_inline_style(qt_app):
    r = Reader(1.0)
    r.read('<defs><radialGradient id="g1" cx="50%" cy="50%" r="50%" fx="30%" fy="25%">')
    r.read('<stop offset="0%" style="stop-color:#ffffff;stop-opacity:0.9"/>')
    r.read('<stop offset="100%" stop-color="#3366aa"/></radialGradient></defs>')
    shapes = r.read('<circle cx="80" cy="80" r="40" style="fill:url(#g1);stroke:#112233;stroke-width:3"/>')
    assert len(shapes) == 1
    s = shapes[0]
    assert s.fill is not None and hasattr(s.fill, "focalPoint")
    assert s.fill.focalPoint().x() < s.fill.center().x()
    assert s.stroke is not None and s.width == 3.0


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0])
def test_figure_surface_sharpness_at_display_scales(qt_app, scale):
    board = Board()
    fig = Figure(
        {"id": "dpi_test", "rect": [100, 80, 400, 260], "size": [400, 260], "title": "DPI Check", "dpr": scale},
        board,
    )
    fig.add('<defs><linearGradient id="sky" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#4f86f7"/><stop offset="100%" stop-color="#1b3a7a"/></linearGradient></defs>')
    fig.add('<rect x="20" y="20" width="360" height="220" rx="16" fill="url(#sky)" stroke="#fffdf8" stroke-width="3"/>')
    fig.add('<text x="200" y="135" font-size="22" fill="#fffdf8" text-anchor="middle">$E = mc^2$</text>')
    while fig.todo:
        fig.keep(fig.todo.pop(0))

    assert fig.ink.devicePixelRatio() == pytest.approx(scale)
    area = fig.area().size()
    assert fig.ink.width() >= int(area.width() * scale)
    assert fig.ink.height() >= int(area.height() * scale)

    jpeg, w, h = fig.snapshot_jpeg()
    assert len(jpeg) > 1000 and w >= 400 and h >= 260


def test_figures_prompt_has_adaptive_sizes_and_explain_more():
    assert "280-420" in FIGURES
    assert "880-1140" in FIGURES
    assert "60-150 shapes" in FIGURES
    assert "30-70 shapes" in FIGURES
    assert "explain more" in FIGURES.lower()


def test_read_request_accepts_second_look_image_b64():
    task, hints, follow, place = _read_request(
        '{"task": "Second look", "image_b64": "AAAA", "image_size": [640, 480], "effort": "medium"}'
    )
    assert task == "Second look"
    assert place["image_b64"] == "AAAA"
    assert place["image_size"] == [640, 480]
    assert place["effort"] == "medium"


def test_large_figure_scales_inside_screen_and_shadows_skip_white_rim(qt_app):
    board = Board()
    # Oversized figure relative to default 800x600 offscreen screen must fit cleanly with left/top >= 0
    fig = Figure({"id": "huge", "rect": [120, 60, 1040, 620], "size": [1040, 620], "title": "Huge"}, board)
    assert fig.frame().left() >= 0
    assert fig.frame().top() >= 0

    # Translucent shadow with no stroke does not paint opaque white sticker rim
    fig_no_title = Figure({"id": "shad", "rect": [100, 100, 300, 200], "size": [300, 200], "title": ""}, board)
    fig_no_title.add('<ellipse cx="150" cy="140" rx="90" ry="20" fill="#000000" fill-opacity="0.22"/>')
    while fig_no_title.todo:
        fig_no_title.keep(fig_no_title.todo.pop(0))
    # Rim buffer stays transparent where only the shadow was drawn
    assert fig_no_title.rim is not None
    c = fig_no_title.rim.pixelColor(fig_no_title.rim.width() // 2, int(fig_no_title.rim.height() * 0.65))
    assert c.alpha() == 0

