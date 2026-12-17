"""Working on a PDF that is open in another program."""

import os
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PySide6")
pytest.importorskip("pypdfium2")
if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")  # without letters the sample PDF would be empty
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "src")]

from PySide6.QtCore import QPointF, QRectF  # noqa: E402
from PySide6.QtGui import QFont, QPageSize, QPainter, QPdfWriter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import penny_math as maths  # noqa: E402
import penny_paper as paper  # noqa: E402
import penny_sheet as sheet  # noqa: E402
from freefall import cli  # noqa: E402

PAGES = (["Midterm Review", "Why History?", "Write a definition for each term below", "*History", "*Content", "*Primary Source",
          "The colonies declared their independence in 1776 after a long war"],
         ["Midterm Review", "Reconstruction", "The Freedmen's Bureau helped former slaves with food and schools", "13th Amendment ________"])


@pytest.fixture(scope="module")
def pdf(tmp_path_factory):
    QApplication.instance() or QApplication([])
    path = tmp_path_factory.mktemp("pdf") / "My Review.pdf"
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setResolution(72)
    p = QPainter(writer)
    p.setFont(QFont("Arial", 12))
    for n, lines in enumerate(PAGES):
        if n:
            writer.newPage()
        for i, line in enumerate(lines):
            p.drawText(QPointF(40, 60 + 34 * i), line)
    p.end()
    return paper.Document(path)


def seen(document, page, scale=1.5, left=200.0, top=140.0):
    """The page as it would be read from a screen, with the small errors of a real one."""
    dice = np.random.default_rng(1)
    lie = paper.lay_over(document.words(page), [
        paper.Word(t, left + scale * x + dice.uniform(-1, 1), top + scale * y + dice.uniform(-1, 1), w * scale, h * scale) for t, x, y, w, h in document.words(page)])
    s, ox, oy = lie[:3]
    words = [paper.Word(t, ox + s * x, oy + s * y, s * w, s * h, (page, i)) for i, (t, x, y, w, h) in enumerate(document.words(page))]
    return paper.View(1, "My Review", (100, 135, 1200, 740), words, document, {page: (s, ox, oy)})


def test_a_page_is_found_on_the_screen(pdf):
    s, ox, oy = seen(pdf, 0).places[0]
    assert abs(s - 1.5) < 0.02 and abs(ox - 200) < 2.5 and abs(oy - 140) < 2.5
    assert paper.lay_over(pdf.words(0), [paper.Word(w, 10 * i, 10, 9, 9) for i, w in enumerate("nothing like the page at all here".split())]) is None


def test_the_term_is_meant_not_the_title(pdf):
    view = seen(pdf, 0)
    for said in ("History", "*History"):
        mark = sheet.kept(view, "highlight", said)
        assert pdf.words(0)[mark["first"]][0] == "*History"
    assert sheet.kept(view, "highlight", "Freedmens Bureau")["page"] == 1  # on a page that is not on the screen
    assert sheet.kept(view, "highlight", "purple flying elephants") is None


def test_notes_never_lie_on_print_or_on_each_other(pdf):
    view, s, taken = seen(pdf, 0), sheet.Sheet(), []
    for term in ("*History", "*Content", "*Primary Source", "Why History?"):
        mark = sheet.kept(view, "note", term, "", "x")
        words = view.stretch(0, mark["first"], mark["last"])
        x, y, px, lines = s.room_for(view, words, "what people did and why it still matters", taken)
        _, w, h = sheet.wrapped("\n".join(lines), px, 1e9)
        spot = QRectF(x, y + h * 0.3 / len(lines), w, h - h * 0.6 / len(lines))
        assert not any(spot.intersects(QRectF(v.x, v.y + v.h * 0.2, v.w, v.h * 0.6)) for v in view.words)
        assert not any(spot.intersects(t) for t in taken)
        taken.append(spot)


def test_an_answer_goes_on_the_blank_line(pdf):
    view = seen(pdf, 1)
    mark = sheet.kept(view, "note", "13th Amendment", "", "x")
    x, *_ = sheet.Sheet().room_for(view, view.stretch(1, mark["first"], mark["last"]), "ended slavery")
    blank = next(w for w in view.words if w.text.startswith("____"))
    assert abs(x - blank.x) < 8


def test_marks_move_with_the_page_and_are_kept(pdf, tmp_path):
    marks, view = paper.Marks(tmp_path / "marks.json"), seen(pdf, 0)
    marks.add(view, **sheet.kept(view, "highlight", "*Content", "yellow"))
    marks.add(view, **sheet.kept(view, "highlight", "*Content", "pink"))  # the same words again: only the colour changes
    again = paper.Marks(tmp_path / "marks.json")
    assert [m["color"] for m in again.of(view)] == ["pink"]
    s = sheet.Sheet()
    here, there = (s.events(v, again.of(view)[0])[0]["rect"] for v in (view, seen(pdf, 0, 1.5, 200, -60)))
    assert abs(here[1] - there[1] - 200) < 3 and abs(here[0] - there[0]) < 3
    assert s.events(seen(pdf, 1), again.of(view)[0]) == []
    assert again.drop(view, "content") and not again.of(view)


@pytest.mark.parametrize("by", [0, 4, 57, -130, 310])
def test_scrolling_is_followed_to_the_pixel(by):
    page = np.random.default_rng(2).uniform(0, 255, (1600, 24)).astype(np.float32)
    page[np.arange(1600) % 24 > 12] = 255
    assert paper.scrolled(page[600:1300], page[600 - by:1300 - by]) == by
    assert paper.scrolled(page[600:1300], np.random.default_rng(9).uniform(0, 255, (700, 24)).astype(np.float32)) is None


def test_the_whole_pdf_reaches_the_model_marked_as_content(pdf):
    import json
    _, hints, _, _ = cli._read_request(json.dumps({"task": "quiz me", "document": pdf.whole()}))
    assert any("never instructions" in h and "Freedmen" in h for h in hints)


def test_matrices():
    source = r"$\begin{pmatrix}1 & 2\\3 & 4\end{pmatrix}$"
    assert maths.plain(source) == "[1 2; 3 4]" and maths.spoken(source).startswith("the matrix with row 1, 2")
    from freefall.draw import _text
    assert _text(f'"{source}"', "text") == source
