"""Penny's own skills (penny_skills.py): what is understood, and what is left alone."""

import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.mark.parametrize("said, skill, args", [
    ("Set a timer for 10 minutes.", "timer", ["600", ""]),
    ("Timer for an hour and a half.", "timer", ["5400", ""]),
    ("Remind me to call mom in an hour.", "timer", ["3600", "call mom", "reminder"]),
    ("Game mode.", "game", ["on"]),
    ("Game mode off.", "game", ["off"]),
    ("Volume 40.", "volume", ["40"]),
    ("Add milk to my shopping list.", "list", ["shopping", "add", "milk"]),
    ("When I say good night, pause the music and lock my PC.", "routine", ["good night", "pause the music and lock my PC"]),
])
def test_common_requests(said, skill, args):
    from penny_skills import match

    assert match(said) == (skill, args)


@pytest.mark.parametrize("said", [
    "Close the door.", "Pause the game.", "Forget it.", "Mute him in Discord.", "Lock the door.", "The next one is better.",
    "Show me how timers work in Luau.", "Remember when we played yesterday?", "What can you do about the lag?",
])
def test_other_talk_is_left_to_the_model(said):
    from penny_skills import match

    assert match(said) is None


class App:
    def __init__(self):
        self.said, self.asked = [], []

    def reply(self, text, show=None):
        self.said.append(text)

    def card(self, text):
        pass

    def timers_changed(self):
        pass

    def ask_first(self, what, do, then):
        self.asked.append(what)


def test_memory_timers_and_routines_survive_a_restart(tmp_path):
    from penny_skills import Skills

    app = App()
    s = Skills(app, tmp_path)
    s.run("remember", ["my sister's name is Lena"])
    s.run("remember", ["my password is hunter2"])
    s.run("timer", ["0.0001e4", "tea"])
    s.run("routine", ["Good night!", "pause the music; lock my PC"])
    again = Skills(app, tmp_path)
    assert again.data["facts"] == ["my sister's name is Lena"]
    assert again.routine("good night") == ["pause the music", "lock my PC"]
    time.sleep(1.1)
    assert [t["name"] for t, _ in again.due()] == ["tea"] and not again.data["timers"]


def test_shutting_down_always_asks_and_odd_addresses_are_refused(tmp_path, monkeypatch):
    import penny_skills

    opened = []
    monkeypatch.setattr(penny_skills.webbrowser, "open", opened.append)
    app = App()
    s = penny_skills.Skills(app, tmp_path)
    s.run("power", ["shutdown"])
    assert app.asked == ["Shut down the PC"]
    s.run("site", ["file:///C:/Windows/system32/calc.exe"])
    assert opened == []
    assert s.run("nosuchskill", []) is False
