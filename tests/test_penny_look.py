"""What Penny shows, and its name."""

import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("PySide6")
if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtGui import QImage, QPainterPath  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import penny_board as board  # noqa: E402
import penny_character as character  # noqa: E402
import penny_figure as figure  # noqa: E402
import penny_marks as marks  # noqa: E402
import penny_math as maths  # noqa: E402
import penny_motion as motion  # noqa: E402
import penny_speech as speech  # noqa: E402
import penny_stage as stage  # noqa: E402
import penny_svg as svg  # noqa: E402


@pytest.fixture
def sheet(monkeypatch):
    QApplication.instance() or QApplication([])
    now = [100.0]
    for module in (board, marks, figure, stage):
        monkeypatch.setattr(module, "clock", lambda: now[0])
    b = board.Board()
    monkeypatch.setattr(b, "wake", lambda: None)

    def play(seconds):
        for _ in range(int(seconds / 0.01)):
            now[0] += 0.01
            b.tick(0.01)

    b.play = play
    return b


@pytest.mark.parametrize("said, rest", [
    ("Penny.", ""), ("Hey Penny, what is photosynthesis?", "what is photosynthesis?"), ("A penny, quiz me.", "quiz me."),
    ("Hey Pen.", ""), ("Hey Penn, what is a cell?", "what is a cell?"), ("What is a cell, Penny?", "What is a cell?")])
def test_she_knows_her_name(said, rest):
    assert speech.WAKE_TEXT.search(said)
    assert speech.clean(said) == rest


@pytest.mark.parametrize("said", ["It cost me a penny.", "Penny's answer was wrong.", "I have a pen.", "Any other ideas?", "Open the window."])
def test_other_talk_is_not_her_name(said):
    assert not speech.WAKE_TEXT.search(said)


def test_she_waits_for_the_end_of_a_thought():
    assert speech.patience("What is photosynthesis?") <= 0.4 and speech.patience("Stop.") <= 0.4
    assert speech.patience("Teach me.") > 1 and speech.patience("So the mitochondria is the") > 1
    assert 0.4 < speech.patience("Open my history homework please.") < 0.7


def test_the_first_words_are_short_so_speaking_starts_at_once():
    parts = speech.pieces("A volcano is a crack in the ground, where hot melted rock finds a way up to the surface. It is loud.")
    assert parts[0] == "A volcano is a crack in the ground," and " ".join(parts).endswith("It is loud.")


def test_the_pen_is_where_the_ink_is(sheet):
    sheet.show_event({"kind": "line", "points": [[100, 100], [500, 300]]})
    line = sheet.marks[0]
    while line.begun is None:
        sheet.play(0.01)
    sheet.play(line.draw_s / 2)
    tip = line.tip()
    assert 150 < tip.x() < 450
    assert abs(sheet.pointer.x - tip.x()) < 0.01 and abs(sheet.pointer.y - tip.y()) < 0.01


def test_one_hand_draws_one_thing_at_a_time_and_all_of_it(sheet):
    for i in range(6):
        sheet.show_event({"kind": "box", "rect": [100 + 150 * i, 100, 100, 60], "text": f"Box {i}"})
    most = 0
    for _ in range(600):
        sheet.play(0.01)
        most = max(most, sum(m.begun is not None and not m.drawn() for m in sheet.marks))
    assert most == 1
    assert all(m.drawn() for m in sheet.marks) and sheet.hand is None


def test_clearing_stops_the_hand(sheet):
    for i in range(3):
        sheet.show_event({"kind": "box", "rect": [100 + 150 * i, 100, 100, 60]})
    sheet.play(0.3)
    sheet.show_event({"kind": "clear"})
    sheet.play(1.0)
    assert not sheet.marks and not sheet.todo and sheet.hand is None and sheet.pointer is None


def test_a_picture_is_drawn_shape_by_shape_then_framed(sheet):
    sheet.show_event({"kind": "figure", "rect": [200, 200, 400, 300], "size": [400, 300], "title": "Two things"})
    sheet.show_event({"kind": "figure_part", "svg": '<circle cx="90" cy="90" r="30" fill="#fff"/>'})
    sheet.show_event({"kind": "figure_part", "svg": '<line x1="200" y1="200" x2="300" y2="200" stroke="#fff"/>'})
    sheet.show_event({"kind": "figure_end"})
    picture = sheet.marks[0]
    assert len(picture.todo) == 2 and picture.tight is None
    sheet.play(3)
    assert not picture.todo and picture.now is None and picture.tight is not None


def test_the_pointer_glides(sheet):
    sheet.fly(QPointF(900, 200), 5)
    before, jumps = sheet.pointer.at(), []
    for _ in range(80):
        sheet.play(0.01)
        at = sheet.pointer.at()
        jumps.append(((at.x() - before.x()) ** 2 + (at.y() - before.y()) ** 2) ** 0.5)
        before = at
    assert sheet.pointer.near() < 2
    assert all(abs(a - b) < 22 for a, b in zip(jumps, jumps[1:]))  # never a jerk


def test_penny_writes_the_voice():
    QApplication.instance() or QApplication([])
    penny = character.Penny()
    for _ in range(400):
        penny.step(0.005, "listening", [0.0] * 12, 0.0, True)
    assert abs(penny.size - 1) < 0.01 and max(abs(y) for _, y, _ in penny.line) < 1.5
    for _ in range(160):
        penny.step(0.005, "speaking", [0.8] * 12, 0.9, True)
    assert max(abs(y) for _, y, _ in penny.line) > 6
    for _ in range(300):
        penny.step(0.005, "speaking", [0.0] * 12, 0.0, False)
    assert penny.closed()


def test_a_highlight_is_one_swipe_for_every_line_of_text(sheet):
    sheet.show_event({"kind": "highlight", "rect": [100, 100, 400, 24]})
    sheet.show_event({"kind": "highlight", "rect": [100, 200, 400, 90]})
    assert [len(m.strokes) for m in sheet.marks] == [1, 3] and sheet.marks[0].tool() == "highlighter"
    sheet.play(0.8)
    assert sheet.pointer.tool == "highlighter"
    sheet.play(4)
    assert sheet.pointer is None or sheet.pointer.tool == "pencil"


# ------------------------------------------------------------- reading SVG
def read(*lines):
    reader = svg.Reader(1.0)
    return [s for line in lines for s in reader.read(line)]


def test_paths_of_every_kind():
    box = read('<path d="M10 10 h40 v20 l-20 10 q-10 5 -20 0 t-5 -5 c0 -5 2 -9 5 -9 s4 -3 5 -6 a5 5 0 01-5 -10 z" fill="none" stroke="#f00"/>')[0].path.boundingRect()
    assert box.left() < 11 and box.right() == 50
    half = read('<path d="M0 0 A10 10 0 0 1 20 0"/>')[0].path.boundingRect()
    assert abs(half.width() - 20) < 0.1 and abs(half.height() - 10) < 0.1 and half.top() < -9.9


def test_groups_gradients_words_and_comments():
    got = read('<!-- plan: body 10,10 to 20,20 -->', '<defs><linearGradient id="g"><stop offset="0%" stop-color="#fff"/><stop offset="100%" stop-color="#000"/></linearGradient></defs>',
               '<g transform="translate(100 50)" fill="#00ff00">', '<circle cx="0" cy="0" r="10"/>', '</g>',
               '<rect x="0" y="0" width="10" height="10" fill="url(#g)"/>', '<text x="5" y="20" font-size="10">A &amp; B</text>')
    assert [s.tag for s in got] == ["circle", "rect", "text"]
    assert got[0].path.boundingRect().center() == QPointF(100, 50) and got[0].fill.name() == "#00ff00"
    assert got[1].flat() is not None and got[2].words == "A & B"


def test_nothing_but_shapes_is_read():
    assert read('<script>alert(1)</script>', '<image href="file:///c:/x.png"/>', '<use href="#a"/>', '<style>*{}</style>') == []
    assert len(read(*['<circle cx="1" cy="1" r="1"/>'] * (svg.MAX_SHAPES + 50))) == svg.MAX_SHAPES


# --------------------------------------------------------------- the board
@pytest.fixture
def world(sheet, monkeypatch):
    s = stage.Stage(lambda: None, lambda: None)
    s.resize(1600, 900)
    s.setFixedSize(1600, 900)
    monkeypatch.setattr(s, "isVisible", lambda: True)
    s.world = stage.WORLDS["blackboard"]
    s.begin(QImage(16, 9, QImage.Format_ARGB32_Premultiplied))
    s.play = lambda seconds: [(sheet.play(0.01), s.tick(0.01)) for _ in range(int(seconds * 100))]
    motion.beat().stop(s.tick)
    s.play(1.2)
    return s


def test_nothing_is_lost_while_the_board_is_still_opening(sheet):
    s = stage.Stage(lambda: None, lambda: None)
    s.world = stage.WORLDS["blackboard"]
    s.show_event({"kind": "text", "at": [100, 100], "text": "hello"})
    assert not s.marks and len(s.early) == 1


def test_what_is_on_the_board_stays_until_it_is_rubbed_out(world):
    world.show_event({"kind": "text", "at": [100, 100], "text": "# Cells"})
    world.show_event({"kind": "label", "at": [100, 400], "text": "nucleus", "id": "n"})
    world.play(60)
    assert len(world.marks) == 3 and len(world.kept) == 3  # the title has a line under it
    assert "Already on it" in " ".join(world.notes())
    world.show_event({"kind": "erase", "id": "n"})
    world.play(3)
    assert len(world.marks) == 2 and len(world.kept) == 2
    world.show_event({"kind": "clear"})
    world.play(3)
    assert not world.marks and not world.kept and world.rubbing is None


def test_your_lines_are_told_to_the_model(world):
    line = board.Line(QPointF(200, 300))
    for x in range(200, 400, 5):
        line.add(QPointF(x, 300))
    line.end()
    world.yours.append(line)
    assert any("drew these lines" in note for note in world.notes())
    x, y, w, h = world.your_lines()[0]
    assert abs(x - 152) < 5 and abs(w - 173) < 12  # in the picture of 1280 wide


@pytest.mark.parametrize("name", ["blackboard", "notebook", "space"])
def test_every_world_can_be_read_on(name):
    from PySide6.QtCore import QSize
    QApplication.instance() or QApplication([])
    w, size = stage.WORLDS[name], QSize(1280, 720)
    picture = w.background(size, 1.0)
    area = w.safe_area(size)
    spot = picture.pixelColor(int(area.center().x()), int(area.center().y()))
    back = spot.lightnessF()
    for ink in w.inks.values():
        assert abs(marks.QColor(ink).lightnessF() - back) > 0.18, ink
    assert area.width() > 900 and area.height() > 450


def test_ink_has_no_holes():
    path = QPainterPath(QPointF(0, 0))
    path.lineTo(100, 0)
    ink, tip = motion.ribbon(motion.sample(path), 16, 1.0, taper=0)
    assert all(ink.contains(QPointF(x, 0)) for x in range(-5, 106, 3)) and tip == QPointF(100, 0)


# ------------------------------------------------------------------- maths
@pytest.mark.parametrize("source, line, words", [
    ("$e^x$", "eˣ", "e to the x"), ("$x^2+1$", "x² + 1", "x squared plus 1"), (r"$\frac{1}{2}$", "1/2", "one half"),
    (r"$\sqrt{x+1}$", "√(x + 1)", "the square root of x plus 1"), ("$b = -5$", "b = −5", "b equals minus 5"),
    ("$H_2O$", "H₂O", "H 2 O"), (r"$\theta \leq 90\degree$", "θ ≤ 90°", "theta is at most 90 degrees"), ("so x^2 grows", "so x² grows", "so x squared grows")])
def test_maths_in_one_line_and_in_words(source, line, words):
    assert maths.plain(source) == line and maths.spoken(source) == words


@pytest.mark.parametrize("text", ["Open my_file_name.txt", "a/b testing", "It costs $5 to $10 now", "C:\\Users\\me", "snake_case_word"])
def test_ordinary_words_are_not_maths(text):
    assert maths.plain(text) == text and maths.spoken(text) == text


def test_maths_is_set_like_on_paper():
    from PySide6.QtGui import QFont
    QApplication.instance() or QApplication([])
    font = QFont("Segoe UI")
    font.setPixelSize(40)
    x, power, fraction, root = (maths.write(t, font) for t in ("$x$", "$x^2$", r"$\frac{a+b}{2}$", r"$\sqrt{x}$"))
    assert power.up > x.up and power.wide < 2 * x.wide + 10
    assert fraction.up + fraction.down > 1.6 * (x.up + x.down) and root.wide > x.wide
    for broken in ("$\\frac{a$", "$x^$", "$}{$", "$\\sqrt$", "$_$", "$\\nothing{x}$", "$" + "{" * 60 + "$"):
        maths.write(broken, font)  # half a formula is no reason to stop a lesson


def test_a_highlighter_finds_the_words(world):
    world.show_event({"kind": "text", "at": [100, 300], "text": "$x = 3$"})
    world.play(2)
    words = world.marks[0].words.box
    world.show_event({"kind": "highlight", "rect": [90, 280, 420, 96]})
    mark = world.marks[-1]
    assert len(mark.strokes) == 1 and abs(mark.rect.center().y() - words.center().y()) < 3 and mark.rect.right() < words.right() + 12
