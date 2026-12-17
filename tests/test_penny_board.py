"""The board and the desk: tools, pages, looks, a PDF to write on, and when she goes there by herself."""

import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
pytest.importorskip("PySide6")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import penny_stage  # noqa: E402
from penny_math import plain  # noqa: E402
from penny_skills import match  # noqa: E402
from penny_tools import Stroke  # noqa: E402


def wait(until, seconds=8):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents()
        time.sleep(0.003)
    assert until()


@pytest.fixture
def stage(monkeypatch):
    monkeypatch.setattr(penny_stage.user32, "GetAsyncKeyState", lambda k: 0, raising=False)
    monkeypatch.setattr(penny_stage.user32, "SetForegroundWindow", lambda h: 0, raising=False)
    s = penny_stage.Stage(lambda: None, lambda: None)
    s.enter("whiteboard")
    wait(lambda: s.on and s.t >= 1)
    yield s
    s.leave()
    wait(lambda: s.world is None)


def put(s, x, y, text, **more):
    s.show_event({"kind": "text", "at": [x + s.x(), y + s.y()], "text": text, **more})
    s.finish_all()
    return s.marks[-1]


def line(s, *points):
    QTest.mousePress(s, Qt.LeftButton, pos=QPoint(*points[0]))
    for p in points[1:]:
        s.mouseMoveEvent(SimpleNamespace(position=lambda p=p: QPointF(*p)))
    QTest.mouseRelease(s, Qt.LeftButton, pos=QPoint(*points[-1]))


def test_text_moves_down_instead_of_covering_text(stage):
    a, b = put(stage, 60, 100, "the first line"), put(stage, 60, 108, "the second line")
    assert b.words.box.top() > a.words.box.center().y() + 5
    assert not b.words.box.adjusted(0, 12, 0, -12).intersects(a.words.box.adjusted(0, 12, 0, -12))


def test_a_long_line_goes_on_below(stage):
    m = put(stage, 60, 60, "many words that do not fit " * 12)
    assert m.words.box.right() <= stage.area().right() + 1 and len(m.words.rows) > 1


def test_your_pen_eraser_and_undo(stage):
    line(stage, (100, 300), (150, 300), (200, 300))
    line(stage, (100, 400), (150, 400), (200, 400))
    word = put(stage, 300, 100, "wrong")
    assert len(stage.yours) == 2 and isinstance(stage.yours[0], Stroke)
    stage.tool = "eraser"
    line(stage, (150, 290), (150, 305))
    assert len(stage.yours) == 1 and word in stage.marks  # only what it touched
    at = word.words.box.center().toPoint()
    line(stage, (at.x(), at.y()), (at.x() + 2, at.y()))
    assert word not in stage.marks
    stage.undo()
    stage.undo()
    assert word in stage.marks and len(stage.yours) == 2


def test_she_can_rub_out_your_lines_too(stage):
    line(stage, (100, 300), (150, 310), (200, 300))
    stage.show_event({"kind": "erase", "rect": [60 + stage.x(), 250 + stage.y(), 240, 120]})
    stage.finish_rubbing()
    assert not stage.yours


def test_pages_and_closing_keep_everything(stage):
    put(stage, 60, 60, "page one")
    stage.new_page()
    assert stage.page == 1 and not stage.marks
    stage.new_page()
    assert len(stage.pages) == 2  # it was still empty
    put(stage, 60, 60, "page two")
    stage.leave()
    wait(lambda: stage.world is None)
    stage.enter("night")
    wait(lambda: stage.on and stage.t >= 1)
    assert [m.text for m in stage.marks] == ["page two"] and stage.marks[0].colour.lightnessF() > 0.8  # readable on the dark board
    stage.go_page(0)
    assert [m.text for m in stage.marks] == ["page one"]


def test_nothing_to_report_is_not_reported(stage):
    assert not any("Already on it" in n for n in stage.notes())
    put(stage, 60, 60, "hello there")
    assert any('"hello there"' in n for n in stage.notes())


# --------------------------------------------------------------- the desk
@pytest.fixture
def desk(stage, tmp_path):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QFont, QPainter, QPdfWriter

    from penny_desk import Drawer
    from penny_paper import Document

    pytest.importorskip("pypdfium2")
    writer = QPdfWriter(str(tmp_path / "sheet.pdf"))
    writer.setResolution(72)
    p = QPainter(writer)
    p.setFont(QFont("Arial", 12))
    for n in range(2):
        if n:
            writer.newPage()
        for i, words in enumerate(("Primary Source", "Secondary Source", f"This is page number {n + 1} of the review")):
            p.drawText(QRect(20, 40 + 60 * i, 400, 30), 0, words)
    p.end()
    stage.drawer = Drawer(tmp_path / "desk.json")
    stage.enter("whiteboard", Document(tmp_path / "sheet.pdf"))
    wait(lambda: stage.desk and stage.on and stage.t >= 1)
    return stage


def test_marks_lie_on_the_words(desk):
    from penny_sheet import Sheet, kept

    view = desk.desk.view(0)
    mark = kept(view, "highlight", "Primary Source", "yellow")
    desk.lay({"p1": Sheet.events(None, view, {**mark, "id": "p1"})})
    box, word = desk.marks[-1].rect, view.stretch(0, 0, 1)
    assert mark["page"] == 0 and abs(box.left() - word[0].x) < 6 and abs(box.center().y() - (word[0].y + word[0].h / 2)) < 6
    assert desk.over_print(desk.marks[-1])  # the print stays black


def test_text_beside_the_page_never_covers_it(desk):
    paper = desk.desk.sheet(0)
    m = put(desk, int(paper.right()) - 30, 80, "the main idea of this part")
    assert m.words.box.left() > paper.right()


def test_a_long_formula_stays_beside_the_page(desk):
    paper = desk.desk.sheet(0)
    m = put(desk, int(paper.right()) + 20, 80, r"$6CO_2 + 6H_2O + light \rightarrow C_6H_{12}O_6 + 6O_2$")
    assert m.words.box.left() > paper.right() and m.words.box.right() <= desk.area().right() + 2


def test_a_note_does_not_take_the_next_line(desk):
    from penny_sheet import Sheet, kept

    view = desk.desk.view(0)
    mark = kept(view, "note", "Primary Source", "", "x")
    spot = view.stretch(0, mark["first"], mark["last"])
    room = Sheet.room_for(None, view, spot, "a source from the very time itself, written down by somebody")
    assert room is None or len(room[3]) == 1


def test_what_is_written_on_a_pdf_is_there_next_time(desk, tmp_path):
    from penny_desk import Drawer

    line(desk, (100, 300), (150, 320), (200, 300))
    put(desk, int(desk.desk.sheet(0).right()) + 40, 80, "# Remember")
    document = desk.desk.document
    desk.leave()
    wait(lambda: desk.world is None)
    desk.books.clear()
    desk.drawer = Drawer(tmp_path / "desk.json")  # as after a restart
    desk.enter("whiteboard", document)
    wait(lambda: desk.on and desk.t >= 1)
    assert len(desk.yours) == 1 and any(m.text == "Remember" and m.title for m in desk.marks)
    assert abs(desk.yours[0].points[0].x() - 100) < 1.5


# ------------------------------------------------------------- going there
def penny_app():
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.SourceFileLoader("penny_app_board", str(ROOT / "app" / "penny_app.pyw"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("penny_app_board", loader))
    loader.exec_module(module)
    return module


@pytest.mark.parametrize("said, big", [
    ("I want to study linear algebra unit three with you", True), ("teach me photosynthesis at the AP level", True),
    ("explain the whole chapter to me", True), ("can you go over chapter 5 with me", True), ("help me prepare for my midterm", True),
    ("explain derivatives step by step", True), ("Now I want to review this PDF together with you", True),
    ("what is gravity", False), ("explain this word to me", False), ("what does this button do", False), ("open youtube and find a song", False),
    ("who was George Washington", False), ("can you draw a cat", False),
])
def test_big_topics_go_to_the_board_and_small_ones_stay(said, big):
    assert bool(penny_app().LESSON.search(said)) is big


@pytest.mark.parametrize("said, what", [
    ("open the whiteboard", ("world", ["board"])), ("take me to the blackboard", ("world", ["blackboard"])), ("open the board", ("world", ["board"])),
    ("put this pdf on the desk", ("desk", [""])), ("close the whiteboard", ("world", ["off"])),
])
def test_places_by_name(said, what):
    assert match(said) == what


@pytest.mark.parametrize("said, what", [
    ("make it dark", "night"), ("switch to dark mode", "night"), ("add a grid", "grid"), ("give me a new page", "new"), ("next page", "next"),
    ("write bigger", "bigger"), ("save the board", "save"), ("undo that", "undo"), ("what is a grid", None), ("draw lines of symmetry", None),
])
def test_the_board_listens_to_wishes(said, what):
    assert next((w for r, w in penny_app().BOARD_SAID if r.match(said)), None) == what


def test_letters_of_sets():
    assert "\u211d" in plain(r"$\mathbb{R}^2$") and "mathbb" not in plain(r"$\mathbb{R}^2$")


def test_the_instructions_fit_the_place():
    sys.path.insert(0, str(ROOT / "src"))
    from freefall.cli import instructions

    board, desk, screen = ("\n".join(instructions(w)) for w in ("board", "desk", "screen"))
    assert "skill page new" in board and "skill world off" in board and "free board" in desk and "free board" not in board
    assert "One fact, one short explanation" in screen


# ------------------------------------------------------- made your own
def test_any_colour_keeps_everything_readable(stage):
    from penny_surfaces import tint

    def contrast(m):
        def light(c):
            v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c.getRgbF()[:3]]
            return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2] + 0.05

        a, b = light(m.colour), light(penny_stage.QColor(stage.world.paper))
        return max(a, b) / min(a, b)

    m = put(stage, 60, 60, "still here")
    for colour in ("#14324a", "#f6efdf", "#000000", "#ffffff", "#17382e"):  # dark to light and back, with writing on it
        tint(colour)
        stage.change(penny_stage.WORLDS["own"])
        assert stage.world.paper == colour and m in stage.marks and contrast(m) > 6


def test_the_menu_page_keeps_every_choice(monkeypatch, tmp_path):
    import penny_boardpage
    import penny_home
    import penny_settings

    monkeypatch.setattr(penny_settings, "HOME", tmp_path)
    monkeypatch.setattr(penny_settings, "FILE", tmp_path / "settings.json")
    told = []
    window = penny_home.HomeWindow(penny=None)
    window.show_page("board")
    page = window.board_page
    for group, name in (("board", "own"), ("colour", "#17382e"), ("paper", "grid"), ("letters", "large"), ("ink", "pink"), ("size", "1.9")):
        page.choose(group, name)
        assert page.tiles[group, name].on
    assert penny_boardpage.chosen() == {"board": "own", "paper": "grid", "letters": "large", "ink": "pink", "size": 1.9, "colour": "#17382e"}
    page.choose("board", "notebook")
    assert not page.tiles["paper", "dots"].isEnabled()  # it has lines of its own
    window.penny = SimpleNamespace(board_style=told.append)
    page.choose("board", "night")
    page.choose("ink", "red")
    assert told == ["night", "ink:red"]  # an open board changes at once
    window.penny = None
    window.deleteLater()


@pytest.mark.parametrize("said", ["customize the whiteboard", "open the whiteboard settings", "change the board color"])
def test_the_menu_by_voice(said):
    assert match(said) == ("settings", ["board"])
