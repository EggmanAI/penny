"""Penny's conversation: you can talk over it, and a question costs one cheap request."""

import asyncio
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
speech = pytest.importorskip("penny_speech")

from freefall.brain.loop import Brain  # noqa: E402
from freefall.cli import _just_asking, _read_request  # noqa: E402

RATE, BLOCK = speech.RATE, speech.BLOCK


def voice_like(pitch, seconds, seed):
    """A buzz with the pitch, harmonics and syllables of a voice."""
    t = np.arange(int(seconds * RATE)) / RATE
    rng = np.random.default_rng(seed)
    phase = 2 * np.pi * np.cumsum(pitch * (1 + 0.15 * np.sin(2 * np.pi * 0.7 * t + seed))) / RATE
    tone = sum(np.sin(k * phase + rng.uniform(0, 6)) / k for k in range(1, 12))
    return tone * (0.55 + 0.45 * np.sin(2 * np.pi * (3 + seed % 2) * t)) * 3000


def talk_over(monkeypatch, echo, you, at=2.0, lag=0.2):
    """Our voice for 4 s, coming back `echo` loud, and yours `you` loud from `at`. When it stopped, or None."""
    events, clock = [], SimpleNamespace(now=1000.0)
    monkeypatch.setattr(speech, "emit", lambda ev, **more: events.append(ev))
    monkeypatch.setattr(speech, "time", SimpleNamespace(monotonic=lambda: clock.now, sleep=time.sleep))
    ours = voice_like(200, 4, 1)
    rng = np.random.default_rng(0)
    mic = rng.normal(0, 8, len(ours))
    room = rng.normal(0, 1, 2400) * np.exp(-np.arange(2400) / 400)
    room[0] = 4
    back, late = np.convolve(ours, room)[: len(ours)], int(lag * RATE)
    if echo:
        mic[late:] += (back * echo / np.sqrt(np.mean(back**2)))[: len(ours) - late]
    if you:
        yours, start = voice_like(120, 1.5, 2), int(at * RATE)
        mic[start : start + len(yours)] += yours * you / np.sqrt(np.mean(yours**2))
    voice = speech.Voice.__new__(speech.Voice)
    voice.__dict__.update(played=speech.collections.deque(), speaking=True, sounding=True, now=("the rest", None),
                          left=None, turn=0, jobs=speech.queue.Queue(), ended=0.0, mute_wake=False)
    for i in range(0, len(ours), BLOCK):
        voice.played.append((clock.now + i / RATE, ours[i : i + BLOCK]))
    listener = speech.Listener(SimpleNamespace(text=lambda *a, **k: ""), voice)
    listener.always = True
    listener.begin(greeted=True, wait=float("inf"))
    for i in range(0, len(mic) - BLOCK, BLOCK):
        clock.now = 1000.0 + (i + BLOCK) / RATE
        listener.feed(np.clip(mic[i : i + BLOCK], -32768, 32767).astype(np.int16))
        if "barge" in events:
            assert voice.left == ("the rest", None) and not voice.speaking
            return i / RATE
    return None


@pytest.mark.parametrize("you", [60, 150, 800])
def test_it_stops_when_you_talk_over_it_on_headphones(monkeypatch, you):
    stopped = talk_over(monkeypatch, echo=0, you=you)
    assert stopped is not None and 0 <= stopped - 2.0 < 0.6


@pytest.mark.parametrize("echo", [0, 100, 500, 2500])
@pytest.mark.parametrize("lag", [0.08, 0.3, 0.6])
def test_its_own_voice_never_stops_it(monkeypatch, echo, lag):
    assert talk_over(monkeypatch, echo=echo, you=0, lag=lag) is None


def test_it_hears_you_through_its_own_echo(monkeypatch):
    stopped = talk_over(monkeypatch, echo=300, you=600)
    assert stopped is not None and 0 <= stopped - 2.0 < 0.8


def test_lines_follow_each_other_and_the_rest_is_kept(monkeypatch):
    played = []

    class Out:
        latency = 0

        def __init__(self, **_): ...
        def start(self): ...
        def abort(self): ...
        def close(self): ...
        def write(self, data):
            played.append(len(data))
            time.sleep(0.004)

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(RawOutputStream=Out))
    monkeypatch.setattr(speech, "mapper", lambda kind: None)
    monkeypatch.setattr(speech, "emit", lambda *a, **k: None)
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(
        SessionOptions=SimpleNamespace, InferenceSession=lambda *a, **k: None))
    monkeypatch.setitem(sys.modules, "kokoro_onnx", SimpleNamespace(Kokoro=SimpleNamespace(
        from_session=lambda *a: SimpleNamespace(create=lambda text, **k: (np.zeros(24000), 24000)))))
    voice, done = speech.Voice(), []
    voice.say("One. Two.", lambda: done.append("a"))
    voice.say("Three.", lambda: done.append("b"), add=True)
    until = time.monotonic() + 5
    while len(done) < 2 and time.monotonic() < until:
        time.sleep(0.01)
    assert done == ["a", "b"] and len(played) == 75
    last = lambda: done.append("d")  # noqa: E731
    voice.say("One. Two.", lambda: done.append("c"))
    voice.say("Three.", last, add=True)
    time.sleep(0.15)  # inside "Two." or late in "One."
    voice.hush(keep=True)
    assert voice.left in (("One. Two. Three.", last), ("Two. Three.", last)) and done == ["a", "b"]


@pytest.mark.parametrize("text, asking", [
    ("Explain it.", True), ("Oh wait, was George Washington a Federalist as well?", True),
    ("Why is there two names for each in the leaders?", True), ("I don't understand it", True),
    ("where is the save button", False), ("open spotify", False), ("what does this button do", False),
    ("can you close this tab", False),
])
def test_only_questions_leave_out_the_button_list(text, asking):
    assert _just_asking(text) is asking


def test_what_never_changes_is_not_in_the_request():
    task, hints, unsure, place = _read_request('{"task": "hi", "history": ["User: a You: b"], "follow_up": true, "ink": false}')
    assert task == "hi" and unsure and sum(map(len, hints)) < 200


def test_moving_the_mouse_stops_only_what_acts():
    brain = SimpleNamespace(
        cfg=SimpleNamespace(patient=True), _acted=False, _moved_on=False, _log=lambda *a, **k: None, takeovers=0,
        _target_pending=False, interrupted=asyncio.Event(),
        executor=SimpleNamespace(held=SimpleNamespace(keys=[], button=None)))
    Brain.interrupt(brain, "user mouse_move")
    assert brain._moved_on and not brain.interrupted.is_set()
    brain._acted = True
    Brain.interrupt(brain, "user mouse_move")
    assert brain.interrupted.is_set()
