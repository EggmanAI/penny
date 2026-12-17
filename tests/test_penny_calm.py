"""Penny keeps time with her own voice, and stays quiet otherwise."""

import array
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "src")]

import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402

import penny_noise as noise  # noqa: E402
import penny_sounds as sounds  # noqa: E402
from freefall import cli  # noqa: E402
from penny_models import friendly_error  # noqa: E402


@pytest.fixture
def penny():
    """The timing part of the app, without windows, voice or model."""
    path = str(Path(__file__).resolve().parents[1] / "app" / "penny_app.pyw")
    loader = importlib.machinery.SourceFileLoader("penny_app_under_test", path)
    app = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(app)

    class P:
        in_time, play_on, drop_script = app.Penny.in_time, app.Penny.play_on, app.Penny.drop_script

        def __init__(self):
            self.script, self.finish = app.collections.deque(), None
            self.sent = self.heard_out = 0
            self.talking = self.cut_off = False
            self.shown, self.ended, self.history, self.said, self.task = [], [], [], ["a"], "t"

        def show_now(self, event):
            self.shown.append(event)

        def on_done(self, *how):
            self.ended.append(how)

        def says(self):
            self.sent, self.talking = self.sent + 1, True

        def sentence_over(self):
            self.heard_out += 1
            self.talking = self.heard_out < self.sent
            self.play_on()

    return P()


def test_a_drawing_waits_for_its_sentence(penny):
    for k in (1, 2, 3):
        penny.says()
        penny.in_time(k)
    assert penny.shown == [1]
    penny.finish = ("done", "x")
    penny.sentence_over()
    assert penny.shown == [1, 2] and not penny.ended
    penny.sentence_over()
    assert penny.shown == [1, 2, 3] and penny.ended == [("done", "x")]


def test_without_words_it_draws_at_once(penny):
    penny.in_time(1)
    assert penny.shown == [1]


def test_what_you_interrupt_is_not_drawn_but_remembered(penny):
    for k in (1, 2, 3):
        penny.says()
        penny.in_time(k)
    penny.finish = ("done", "x")
    penny.drop_script()
    assert not penny.script and penny.shown == [1] and not penny.ended and "went on" in penny.history[0][1]


def middle(raw):
    """The middle pitch of a sound."""
    np = pytest.importorskip("numpy")
    x = np.array(array.array("h", raw), float)
    power, pitch = np.abs(np.fft.rfft(x)) ** 2, np.fft.rfftfreq(len(x), 1 / sounds.RATE)
    return float(pitch[np.searchsorted(np.cumsum(power), power.sum() / 2)])


def test_chalk_and_pencil_do_not_sound_alike():
    for seed in range(5):
        assert middle(sounds.pencil(0.8, 0.5, seed)) > 2.5 * middle(sounds.chalk(0.8, 0.5, seed))


def test_tools_are_soft_and_not_heard_for_every_line():
    quiet = noise.Noise.__new__(noise.Noise)
    played, quiet.busy_until = [], 0.0
    quiet.play = lambda what, *args, gain: played.append((what, gain))
    for _ in range(30):
        quiet.tool("chalk", 0.5, 300, under=True)
    quiet.tool("chalk", 0.05)
    assert len(played) == 1 and played[0][1] <= 0.2


def test_a_used_up_plan_is_said_plainly():
    said, page = friendly_error("You've hit your 5-hour limit · resets 3:40pm (Europe/Paris)")
    assert "limit" in said and "3:40pm" in said and "Europe" not in said and page == ""


def test_she_is_told_not_to_ask():
    assert "Never end with a question" in cli.TALK
