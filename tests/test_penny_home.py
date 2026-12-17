"""Tests for Step 2: Unified Penny Home & Settings window, voice settings skill, and guided first start."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication

import penny_home
import penny_settings
from penny_memory import StudyMemory
from penny_skills import match


@pytest.fixture(scope="module")
def qt_app():
    return QApplication.instance() or QApplication([])


class _FakeSpeech:
    def __init__(self):
        self.ready = True
        self.sent = []

    def send(self, cmd, **kw):
        self.sent.append((cmd, kw))


class _FakeNoise:
    def __init__(self):
        self.on = True


class _FakePenny:
    def __init__(self, tmp_path: Path):
        self.mic_ok = True
        self.always = True
        self.voice = ("female", 1.08)
        self.speech = _FakeSpeech()
        self.noise = _FakeNoise()
        self.study = StudyMemory(tmp_path / "study.json")
        self.study.add("Biology", "What makes food in a plant cell?", "Chloroplast", "said nucleus")
        self.study.add("Physics", "What is Newton's second law?", "F = ma", "forgot mass")
        self.called = 0
        self.typed = 0
        self.handled = []
        self.model_reloaded = 0

    def call(self):
        self.called += 1

    def type_instead(self):
        self.typed += 1

    def handle(self, text):
        self.handled.append(text)

    def new_model(self):
        self.model_reloaded += 1

    def set_always(self, on):
        self.always = on
        self.speech.send("always", on=on)

    def set_sounds(self, on):
        self.noise.on = on


def test_voice_command_matches_open_settings():
    assert match("open settings") == ("settings", [])
    assert match("Hey Penny, open your settings please") == ("settings", [])
    assert match("show penny preferences") == ("settings", [])


def test_home_window_pages_live_updates_and_close_keeps_running(qt_app, tmp_path, monkeypatch):
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(penny_settings, "HOME", tmp_path)
    monkeypatch.setattr(penny_settings, "FILE", settings_file)
    monkeypatch.setattr(penny_home, "HOME", tmp_path)
    penny_settings.save(provider="gemini:gemini-3.6-flash", always=True, sounds=True)

    penny = _FakePenny(tmp_path)
    win = penny_home.HomeWindow(penny=penny)
    assert win.windowTitle() == "Penny"

    # Navigate every page cleanly
    for key in penny_home.HomeWindow.PAGES:
        win.show_page(key)
        assert win.stack.currentWidget() is win.page_widgets[key]

    # Live voice & hearing controls update Penny immediately without restart
    win.show_page("voice")
    win._set_voice("british")
    win._set_speed(125)
    assert ("voice", {"name": "british", "speed": 1.08}) in penny.speech.sent
    assert ("voice", {"name": "british", "speed": 1.25}) in penny.speech.sent

    win.always_cb.setChecked(False)
    assert penny.always is False
    assert penny_settings.load()["always"] is False

    win.sounds_cb.setChecked(False)
    assert penny.noise.on is False

    # Mic test feedback
    win._start_mic_test()
    assert ("test_mic", {}) in penny.speech.sent
    win.show_mic_test_result(True, "hello penny")
    assert "hello penny" in win.mic_test_result.text()

    # Learning page displays stats and supports forgetting
    win.show_page("learning")
    assert win.stat_total._val.text() == "2"
    win._forget_words("plant cell")
    assert win.stat_total._val.text() == "1"

    # Closing the window hides it rather than quitting Penny
    win.show()
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert not ev.isAccepted()
    assert not win.isVisible()


def test_guided_first_start_wizard_walks_three_steps(qt_app, tmp_path, monkeypatch):
    monkeypatch.setattr(penny_settings, "HOME", tmp_path)
    monkeypatch.setattr(penny_settings, "FILE", tmp_path / "settings.json")
    monkeypatch.setattr(penny_home, "HOME", tmp_path)

    win = penny_home.HomeWindow(first_start=True)
    assert win.first_start is True
    assert not win.sidebar.isVisible()
    assert "Step 1 of 3" in win.wiz_title.text()

    win._wiz_on()
    assert "Step 2 of 3" in win.wiz_title.text()
    assert win.stack.currentWidget() is win.page_widgets["voice"]

    win._wiz_next()
    assert "Step 3 of 3" in win.wiz_title.text()
    assert win.stack.currentWidget() is win.page_widgets["look"]

    win._wiz_next()
    assert win.first_start is False
    assert win._setup_accepted is True
    assert win.stack.currentWidget() is win.page_widgets["home"]
