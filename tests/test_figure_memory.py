"""Tests for Step 1: remembering drawings and editing them in place (add, fix, move, resize, scale, redraw)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from freefall.act.show import figure_event
from freefall.commands import Command, LineParser
from freefall.types import DisplayGeometry, Frame
from penny_board import Board


@pytest.fixture(scope="module")
def qt_app():
    return QApplication.instance() or QApplication([])


def _fake_frame(w=1280, h=720) -> Frame:
    return Frame(
        jpeg=b"",
        width=w,
        height=h,
        t=0.0,
        seq=1,
        display=DisplayGeometry(display_id=1, x=0.0, y=0.0, width_pt=float(w), height_pt=float(h), scale=1.0),
    )


def _feed_to_board(board: Board, script: str, frame: Frame | None = None):
    frame = frame or _fake_frame()
    events = []
    parser = LineParser(
        width=frame.width,
        height=frame.height,
        on_figure=lambda what, data: events.append(figure_event(what, data, frame)),
    )
    cmds = parser.feed(script) + parser.flush()
    for ev in events:
        board.show_event(ev)
    # Finish animating all queued strokes immediately for deterministic assertions and rendering.
    for m in board.marks:
        if m.kind == "figure":
            while m.todo:
                m.keep(m.todo.pop(0))
            if m.now is not None:
                m.keep(m.now)
                m.now = None
            if m.ended:
                m.tighten()
    return cmds, events


def _render_figure_png(fig, width=1280, height=720, out_path: Path | None = None) -> QImage:
    img = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#14161d"))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    fig.paint(p)
    p.end()
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(out_path))
    return img


def test_parser_supports_figure_id_and_all_edit_commands():
    seen = []
    p = LineParser(width=1280, height=720, on_figure=lambda w, d: seen.append((w, d)))
    script = "\n".join([
        'figure @cell 200 120 480 340 "Plant cell"',
        '<rect id="cell_wall" x="20" y="20" width="440" height="300" rx="28" fill="#2d5a3d" stroke="#7fd39a" stroke-width="5"/>',
        "end",
        "figure @cell add",
        '<text x="340" y="120" font-size="18" fill="#fffdf8">Nucleus</text>',
        "end",
        "figure @cell fix nucleus",
        '<circle id="nucleus" cx="220" cy="170" r="46" fill="#9a67ea" stroke="#fffdf8" stroke-width="3"/>',
        "end",
        "figure @cell move 120 80",
        "figure @cell resize 640 460",
        "figure @cell scale 1.3",
        "figure @cell place 100 60 700 500",
        'figure @cell redraw 140 90 600 420 "Plant cell v2"',
        '<rect x="10" y="10" width="580" height="400"/>',
        "end",
    ]) + "\n"
    cmds = p.feed(script) + p.flush()
    assert sum(1 for c in cmds if isinstance(c, Command) and c.verb == "figure") == 8
    kinds = [(w, d.get("action") if isinstance(d, dict) else None) for w, d in seen]
    assert ("start", None) in kinds
    for act in ("add", "replace", "move", "resize", "scale", "place", "redraw"):
        assert ("edit", act) in kinds


def test_three_turn_plant_cell_edit_flow(qt_app, tmp_path):
    """Test: 'draw a plant cell' -> 'add a label to the nucleus' -> 'make it bigger' edits the same drawing."""
    board = Board()
    frame = _fake_frame(1280, 720)

    # Turn 1: draw a plant cell
    turn1 = """
figure @cell 280 150 480 340 "Plant cell"
<rect id="cell_wall" x="24" y="24" width="432" height="292" rx="34" fill="#2b593c" stroke="#7fd39a" stroke-width="6"/>
<rect id="membrane" x="38" y="38" width="404" height="264" rx="26" fill="#3a724d" stroke="#a6e3b8" stroke-width="2"/>
<ellipse id="vacuole" cx="295" cy="185" rx="100" ry="72" fill="#4f9de0" fill-opacity="0.65" stroke="#9cd0ff" stroke-width="3"/>
<circle id="nucleus" cx="150" cy="165" r="44" fill="#8b5cf6" stroke="#e4d4ff" stroke-width="3"/>
<ellipse id="chloroplast" cx="165" cy="255" rx="28" ry="14" fill="#34c759" stroke="#bbf7d0" stroke-width="2"/>
<text x="295" y="190" font-size="16" fill="#fffdf8" text-anchor="middle">Vacuole</text>
end
"""
    _feed_to_board(board, turn1, frame)
    figs = [m for m in board.marks if m.kind == "figure" and m.gone is None]
    assert len(figs) == 1
    cell = figs[0]
    assert cell.id == "cell"
    assert cell.raw_title == "Plant cell"
    w1, h1 = cell.rect.width(), cell.rect.height()

    notes1 = board.notes()
    joined1 = " ".join(notes1)
    assert "@cell" in joined1
    assert "Plant cell" in joined1
    assert "nucleus" in joined1.lower()
    assert "Vacuole" in joined1
    # Budget check: well under 400 tokens (~1600 chars)
    assert len(joined1) < 1200

    # Turn 2: add a label to the nucleus (edits the SAME figure)
    turn2 = """
figure @cell add
<line x1="150" y1="120" x2="150" y2="72" stroke="#ffc636" stroke-width="2.5"/>
<text x="150" y="64" font-size="18" fill="#ffc636" text-anchor="middle">Nucleus</text>
end
"""
    _feed_to_board(board, turn2, frame)
    figs = [m for m in board.marks if m.kind == "figure" and m.gone is None]
    assert len(figs) == 1
    assert figs[0] is cell
    notes2 = " ".join(board.notes())
    assert "Nucleus" in notes2
    assert "Vacuole" in notes2  # original labels preserved

    # Turn 3: make it bigger (rescales the SAME figure sharply)
    turn3 = "figure @cell scale 1.35\n"
    _feed_to_board(board, turn3, frame)
    figs = [m for m in board.marks if m.kind == "figure" and m.gone is None]
    assert len(figs) == 1
    assert figs[0] is cell
    assert cell.rect.width() > w1 * 1.25
    assert cell.rect.height() > h1 * 1.25
    notes3 = " ".join(board.notes())
    assert "Nucleus" in notes3 and "Vacuole" in notes3
    assert len(notes3) < 1200

    # Verify visual render doesn't crash and produces non-empty pixels
    img = _render_figure_png(cell, out_path=tmp_path / "cell_scaled.png")
    assert (tmp_path / "cell_scaled.png").stat().st_size > 1000
    assert img.width() == 1280


def test_fix_part_move_and_redraw_keep_same_id(qt_app):
    board = Board()
    frame = _fake_frame(1280, 720)
    _feed_to_board(
        board,
        'figure 200 100 400 300 "Cell"\n'
        '<circle id="nucleus" cx="150" cy="150" r="30" fill="#8855dd"/>\n'
        '<text x="150" y="95" font-size="16" fill="#fff">Old label</text>\n'
        "end\n",
        frame,
    )
    fig = board.find_figure()
    assert fig is not None
    auto_id = fig.id
    assert auto_id.startswith("fig")

    # Fix nucleus + replace old label
    _feed_to_board(
        board,
        f'figure @{auto_id} fix nucleus\n'
        '<circle id="nucleus" cx="200" cy="160" r="45" fill="#ff8f70"/>\n'
        "end\n",
        frame,
    )
    assert any(n == "nucleus" and x == 200 for n, x, y in fig.parts)

    # Move it
    old_left = fig.rect.left()
    _feed_to_board(board, f"figure @{auto_id} move 60 50\n", frame)
    assert fig.rect.left() != old_left

    # Redraw it under the same id
    _feed_to_board(
        board,
        f'figure @{auto_id} redraw 180 120 500 360 "Cell v2"\n'
        '<rect id="wall" x="10" y="10" width="480" height="340" fill="#336644"/>\n'
        "end\n",
        frame,
    )
    assert fig.id == auto_id
    assert fig.raw_title == "Cell v2"
    assert any(n == "wall" for n, _, _ in fig.parts)
    assert not any(n == "nucleus" for n, _, _ in fig.parts)


def test_board_notes_stay_under_400_tokens_with_many_parts(qt_app):
    board = Board()
    frame = _fake_frame(1280, 720)
    lines = ['figure @big 100 60 800 500 "Huge detailed anatomy diagram"']
    for i in range(25):
        lines.append(f'<circle id="part_number_{i}" cx="{40 + i * 25}" cy="{80 + (i % 5) * 60}" r="14" fill="#ffc636"/>')
        lines.append(f'<text x="{40 + i * 25}" y="{60 + (i % 5) * 60}" font-size="14" fill="#fff">Organelle {i}</text>')
    lines.append("end\n")
    _feed_to_board(board, "\n".join(lines), frame)
    notes = " ".join(board.notes())
    # Conservative 4 chars/token estimate -> strictly under 400 tokens (1600 chars)
    assert len(notes) < 1200
