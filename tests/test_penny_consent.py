"""Penny asks only when it matters, and one short "yes" is enough."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from freefall.commands import Command, parse_line  # noqa: E402
from freefall.consent import asked_for, question  # noqa: E402

UNKNOWN = "the focused element is unknown"
CLOSES = "quits or closes: control+w"


def line(text):
    cmd = parse_line(text, width=1280, height=720)
    assert isinstance(cmd, Command), cmd
    return cmd


@pytest.mark.parametrize("command, reason, task, typed, fine", [
    ("press return", UNKNOWN, "Search it and then open the first video.", "linear algebra unit 1", True),
    ("press return", UNKNOWN, "open youtube", "youtube.com", True),
    ("press ctrl+w", CLOSES, "close this tab please", "", True),
    # These still ask.
    ("press return", UNKNOWN, "write hello to Bob and send it", "hello", False),
    ("press return", UNKNOWN, "search for Bob and message him", "hello", False),
    ("press return", UNKNOWN, "open discord", "", False),
    ("press return", 'the focused element is text area "Message Bob", where Return may send', "find Bob", "hi", False),
    ("press return", "risk 0.90 >= 0.6", "search it", "x", False),
    ("press ctrl+w", CLOSES, "go to the next page", "", False),
    ("press shift+delete", "deletes: delete+shift", "find the file and open it", "x", False),
])
def test_only_what_you_asked_for_is_not_asked_again(command, reason, task, typed, fine):
    assert asked_for(line(command), reason, task, typed) is fine


def test_a_typed_search_with_its_enter():
    cmd = line(r'type "linear algebra\n"')
    assert asked_for(cmd, "multiline text presses Return", "search linear algebra")
    assert not asked_for(cmd, "multiline text presses Return", "reply to Ana")


def test_the_question_is_short_and_plain():
    assert question(line("press return"), UNKNOWN) == "Should I press Enter?"
    assert question(line("press ctrl+w"), CLOSES) == "Should I close this?"
    for q in (question(line("click 5 5"), "risk 0.90 >= 0.6"), question(line("press shift+delete"), "deletes: delete+shift")):
        assert q.endswith("?") and "risk 0" not in q and "okay" not in q.lower()  # "okay" is an answer: never in the question
