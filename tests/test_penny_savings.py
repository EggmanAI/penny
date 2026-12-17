"""What a request costs: she listens only in a conversation, and sends only what the question needs."""

import io
import os
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from freefall.cli import UNSURE, _calm_spot, _needs, _read_request, instructions  # noqa: E402


@pytest.mark.parametrize("task, picture, buttons", [
    ("Explain to me the Riemann hypothesis.", False, False),
    ("photosynthesis at the AP biology level.", False, False),
    ("Can you explain it with images?", False, False),
    ("draw me a horse", False, False),
    ("How's your day?", False, False),
    ("what does this mean?", True, False),
    ("help me with question 4", True, False),
    ("where is the save button", True, True),
    ("Could you close the Google tab that I have on open right now?", True, True),
    ("Uh open Spotify and pick me an open DJ.", True, True),
    ("öffne den Browser", True, True),
])
def test_only_what_the_question_needs_is_sent(task, picture, buttons):
    assert _needs(task, {}) == (picture, buttons)


def test_on_the_board_the_notes_do():
    assert _needs("explain the multiplication part", {"board": True}) == (False, False)
    assert _needs("is this equal to y?", {"board": True}) == (True, False)
    assert _needs("how did I do", {"board": True, "look": True}) == (True, False)  # you drew something
    assert _needs("explain this", {"board": True, "empty": True}) == (False, False)


def test_a_short_answer_belongs_to_what_came_before():
    assert _needs("the second one", {"history": ["User: open Roblox You: Which one?"]}) == (True, True)
    assert _needs("again", {"history": ["User: explain gravity You: ..."]}) == (False, False)


def test_a_pdf_is_read_from_its_text():
    _, _, _, place = _read_request('{"task": "x", "notes": ["PDF in front: \\"a\\", 3 pages"]}')
    assert place["paper"] == "known"
    assert _needs("what was the Stono rebellion", place) == (False, False)
    assert _needs("highlight important parts", place) == (False, False)
    assert _needs("what is on this map", place) == (True, False)
    assert _needs("summarise it", {"paper": "lost"}) == (True, False)


def test_three_sets_of_instructions_and_no_more():
    board, paper, screen = ("\n".join(instructions(w)) for w in ("board", "paper", "screen"))
    assert "skill mark highlight" in paper and "skill mark highlight" not in screen + board
    assert UNSURE in screen and UNSURE not in board
    for each in (board, paper, screen):  # how she teaches and draws is never left out
        assert "Teaching is your main job" in each and "60-150 shapes" in each and "LaTeX" in each
    assert instructions("board") == instructions("board")


def test_a_drawing_goes_where_the_screen_is_empty():
    np = pytest.importorskip("numpy")
    from PIL import Image

    picture = np.random.default_rng(0).integers(0, 255, (720, 1280), dtype=np.uint8)
    picture[:, 480:] = 30
    out = io.BytesIO()
    Image.fromarray(picture).save(out, "JPEG")
    x, y, w, h = _calm_spot(SimpleNamespace(jpeg=out.getvalue(), width=1280, height=720))
    assert x >= 440 and x + w <= 1280 and y + h <= 720 and w > 600


def test_blind_it_clicks_nothing_and_gets_the_picture_next():
    import asyncio

    from freefall.brain.loop import Brain
    from freefall.commands import Command

    ran = []
    brain = Brain.__new__(Brain)
    brain.__dict__.update(
        _seen=False, _look=False, _blinded=False, _refused_turn=False, _turn_verbs=set(), feedback=[], clock=SimpleNamespace(now=lambda: 0.0),
        _not_run=lambda cmd: ran.append(cmd.verb), _finish_timing=lambda t: None, killswitch=SimpleNamespace(stopped=False),
        _hold_points={}, _spoiled=None, _releasing=False, interrupted=asyncio.Event(), cfg=SimpleNamespace(hands_off=False))
    for cmd in (Command("click", {"x": 5, "y": 5}, "click 5 5", None), Command("done", {"text": "clicked"}, 'done "clicked"', None)):
        asyncio.run(brain._dispatch(cmd, SimpleNamespace(extra={}), None, None, None))
    assert ran == ["click", "done"] and brain._look and brain._blinded and len(brain.feedback) == 1


# ------------------------------------------------------------ the conversation
@pytest.fixture
def penny(monkeypatch, tmp_path):
    pytest.importorskip("PySide6")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.SourceFileLoader("penny_app", str(Path(__file__).resolve().parents[1] / "app" / "penny_app.pyw"))
    app = importlib.util.module_from_spec(importlib.util.spec_from_loader("penny_app", loader))
    loader.exec_module(app)

    class Any(SimpleNamespace):
        def __getattr__(self, name):
            return lambda *a, **k: None

    sent, asked = [], []
    p = app.Penny.__new__(app.Penny)
    app.QObject.__init__(p)
    p.__dict__.update(
        always=False, open=False, mic_on=True, until=0.0, called=False, brief=False, diary=False, task="", not_us=0, not_us_at=0.0,
        state="waiting", follow_up=False, expecting=False, cut_off=False, your_turn=False, gaming=False, queue=[], local=None, after=None,
        talking=False, unsure=False, home=None, mic_ok=True, spare=None, history=[],
        stage=Any(on=False), paper=Any(view=None), line=Any(), glow=Any(), choices=Any(), typing=Any(), question=Any(), sheet=Any(),
        ink=Any(drawing=False), engine=Any(busy=False), skills=Any(routine=lambda t: None),
        speech=Any(ready=True, send=lambda cmd, **k: sent.append((cmd, k.get("on")))))
    p.linger = QTimer(p, singleShot=True)
    p.handle = asked.append
    p.quiet = lambda: None
    p.sent_, p.asked, p.app = sent, asked, app
    return p


def say(p, text, named=False):
    p.on_speech({"ev": "text", "text": text, "named": named})


def test_her_name_opens_a_conversation(penny):
    penny.on_speech({"ev": "wake"})
    assert penny.open and ("always", True) in penny.sent_ and 8_000 < penny.linger.interval() <= 10_000
    say(penny, "the moon landing")  # right after the name, whatever it is
    assert penny.asked == ["the moon landing"] and not penny.follow_up
    penny.keep_listening()
    say(penny, "and the second one")
    assert len(penny.asked) == 2 and penny.follow_up


def test_the_room_is_not_sent(penny):
    penny.on_speech({"ev": "wake"})
    say(penny, "what is gravity")
    penny.keep_listening()
    say(penny, "Yeah, I get it.")
    say(penny, "It looks pretty good.")
    penny.not_us, penny.not_us_at = 1, time.monotonic()  # the model has just said: that was not for me
    say(penny, "Come on, Mom, baby.")
    assert penny.asked == ["what is gravity"] and penny.open
    say(penny, "I don't understand the second part")
    assert len(penny.asked) == 2


def test_after_a_silence_only_her_name_counts(penny):
    penny.on_speech({"ev": "wake"})
    penny.tired()
    assert not penny.open and penny.sent_[-2:] == [("always", False), ("cancel", None)] and penny.state == "waiting"


def test_noise_does_not_keep_it_open(penny):
    penny.on_speech({"ev": "wake"})
    penny.until = time.monotonic() + 30
    penny.settle()
    assert 28_000 < penny.linger.interval() <= 30_000
    penny.until = time.monotonic()
    penny.settle()
    assert not penny.open


def test_at_the_board_she_stays(penny):
    penny.stage.on = True
    penny.on_speech({"ev": "wake"})
    assert penny.linger.interval() > 800_000
    penny.rest()
    assert penny.open and penny.state == "listening"
    penny.tired()
    assert not penny.open


@pytest.mark.parametrize("state", ["listening", "working", "speaking"])
@pytest.mark.parametrize("words", ["the second one in the middle", "is this right?", "linear algebra unit three", "and that arrow there", "that is right?"])
def test_what_you_say_in_a_lesson_is_never_dropped(penny, state, words):
    cut = []
    penny.cut_in = lambda text, named: cut.append(text)
    penny.stage.on, penny.open, penny.state, penny.not_us, penny.not_us_at = True, True, state, 2, time.monotonic()
    say(penny, words)
    assert penny.asked + cut == [words]


def test_okay_does_not_start_the_lesson_again(penny):
    penny.stage.on, penny.open, penny.state = True, True, "speaking"
    say(penny, "Okay.")
    say(penny, "Oh yeah, I get it")
    assert not penny.asked


def test_after_stop_she_still_hears_you_and_stays_loaded(penny):
    loads = []
    penny.engine.prepare, penny.engine.unload = lambda: loads.append("load"), lambda: loads.append("unload")
    penny.on_speech({"ev": "wake"})
    say(penny, "stop", named=True)
    assert penny.open and penny.state == "listening" and "unload" not in loads
    say(penny, "explain the first part")
    assert penny.asked == ["explain the first part"]


def test_always_listen_is_as_before(penny):
    penny.always = penny.open = True
    say(penny, "Roblox Ashley is here")
    penny.rest()
    assert penny.asked == ["Roblox Ashley is here"] and penny.open


def test_older_turns_are_shortened(penny):
    penny.history = [(0, f"User: {i} You: " + "word " * 170) for i in range(6)]
    out = penny.recent()
    assert len(out) == 4 and len(out[-1]) > 800 and all(len(h) <= penny.app.OLDER_CHARS + 1 for h in out[:-1])


def test_the_sentence_with_her_name_is_not_cut_when_the_ears_open(monkeypatch):
    speech = pytest.importorskip("penny_speech")
    monkeypatch.setattr(speech, "emit", lambda *a, **k: None)
    listener = speech.Listener(SimpleNamespace(text=lambda *a, **k: ""), SimpleNamespace(speaking=False))
    listener.begin([1, 2, 3])
    listener.listen_always(True)
    assert listener.audio == [1, 2, 3] and listener.capturing and listener.wait == float("inf")
    listener.listen_always(False)
    assert not listener.capturing


@pytest.mark.parametrize("words, answer", [
    ("Yes.", True), ("Yes?", True), ("yeah do it", True), ("I said yes", True), ("Okay.", True), ("Yes, yes, yes!", True), ("Penny, yes", True),
    ("No.", False), ("no don't", False), ("wait stop", False), ("Mm-hmm.", None), ("what was that", None),
    ("yeah so then he told me that it was already too late for that", None),
])
def test_one_yes_is_enough(penny, words, answer):
    said = []
    penny.decide, penny.speak, penny.state, penny.asked_again = said.append, lambda *a, **k: None, "asking", False
    say(penny, words)
    assert said == ([] if answer is None else [answer])


def test_calling_her_name_does_not_cancel_the_question(penny):
    penny.state, penny.stop = "asking", lambda: pytest.fail("cancelled")
    penny.on_speech({"ev": "wake"})
    assert penny.state == "asking"


@pytest.mark.parametrize("words, closes", [
    ("Wait, close this whiteboard.", True), ("close the board", True), ("It's not closed.", True), ("no close it bro", True),
    ("close this and explain linear algebra to me", False), ("is it closed under addition", False), ("leave space for me to draw", False),
    ("don't close the board", False),
])
def test_close_really_closes_the_board(penny, words, closes):
    left = []
    penny.stage.on, penny.open, penny.state = True, True, "listening"
    penny.leave = lambda: left.append(1)
    penny.handle = lambda text: penny.own_command(text) or penny.asked.append(text)
    say(penny, words)
    assert bool(left) is closes and bool(penny.asked) is not closes


def test_a_key_press_is_not_a_voice():
    np, speech = pytest.importorskip("numpy"), pytest.importorskip("penny_speech")
    t = np.arange(1920) / speech.RATE
    voice = sum(np.sin(2 * np.pi * 130 * k * t) / k for k in range(1, 9)) * 2000
    key = np.sin(2 * np.pi * 200 * t) * np.exp(-t / 0.02) * 4000
    assert speech.steadiness(voice) > speech.STEADY > 0.5 > speech.steadiness(key)


@pytest.mark.parametrize("words, hers", [
    ("Hey Penny.", True), ("A penny, what is gravity?", True), ("By Benny.", True), ("Helipani.", True), ("Depending what is gravity?", True),
    ("Epenny, what is this", True), ("If any, what is gravity?", True),
    ("Depending on the weather we could go.", False), ("If any of you want some.", False), ("By the way, look.", False), ("Happy birthday.", False),
    ("Happening now.", False), ("Hey buddy.", False), ("I spent every penny of it on games.", False),
])
def test_her_name_said_fast(words, hers):
    speech = pytest.importorskip("penny_speech")
    assert bool(speech.WAKE_TEXT.search(words)) is hers
    if words == "Depending what is gravity?":
        assert speech.clean(words) == "what is gravity?"
