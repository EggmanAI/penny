"""Tests for Step 4: face-free minimal pencil/tools and pluggable themes (Classic, Blue, gitignored Claude)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

import penny_character
import penny_home
import penny_settings
import penny_themes


@pytest.fixture(scope="module")
def qt_app():
    return QApplication.instance() or QApplication([])


def test_minimal_pencil_and_tools_have_no_face(qt_app):
    assert not hasattr(penny_character, "paint_face")
    img = QImage(320, 120, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    for x, fn in (
        (45, lambda q: penny_character.paint_penny(q, 60, 18)),
        (120, lambda q: penny_character.paint_chalk(q, QColor("#f4f3ea"))),
        (195, lambda q: penny_character.paint_highlighter(q, QColor("#ffe48a"))),
        (270, lambda q: penny_character.paint_eraser(q)),
    ):
        p.save()
        p.translate(x, 96)
        fn(p)
        p.restore()
    p.end()
    # Non-empty pixels rendered cleanly
    assert img.pixelColor(45, 65).alpha() > 0


def test_themes_discover_classic_and_blue_and_claude_only_when_file_exists(qt_app, tmp_path, monkeypatch):
    themes = penny_themes.list_themes()
    ids = [t["id"] for t in themes]
    assert "classic" in ids
    assert "blue" in ids

    # Claude theme is listed in .gitignore so it never reaches public builds
    gitignore = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert "penny_themes/theme_claude.py" in gitignore

    # Simulate a clean public checkout without theme_claude.py
    public_dir = tmp_path / "public_themes"
    public_dir.mkdir()
    src_dir = Path(penny_themes.__file__).resolve().parent
    (public_dir / "theme_classic.py").write_text((src_dir / "theme_classic.py").read_text(encoding="utf-8"), encoding="utf-8")
    (public_dir / "theme_blue.py").write_text((src_dir / "theme_blue.py").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(penny_themes, "_DIR", public_dir)
    pub_ids = [t["id"] for t in penny_themes.list_themes()]
    assert pub_ids == ["classic", "blue"]
    # Requesting missing 'claude' falls back cleanly to 'classic'
    assert penny_themes.get_theme("claude")["id"] == "classic"


def test_all_loaded_themes_render_indicators_and_home_window(qt_app, tmp_path, monkeypatch):
    monkeypatch.setattr(penny_settings, "HOME", tmp_path)
    monkeypatch.setattr(penny_settings, "FILE", tmp_path / "settings.json")
    monkeypatch.setattr(penny_home, "HOME", tmp_path)
    penny_settings.save(provider="claudecode:claude-sonnet-5-5")

    win = penny_home.HomeWindow()
    win.show_page("look")
    for theme in penny_themes.list_themes():
        ind = theme["make_indicator"]()
        for _ in range(20):
            ind.step(0.03, "speaking", [0.6] * 12, 0.65, True, False)
        img = QImage(200, 140, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        ind.paint(p, QRectF(0, 0, 200, 140))
        p.end()
        assert not ind.closed()
        win._select_theme(theme["id"])
        assert penny_settings.load()["theme"] == theme["id"]
