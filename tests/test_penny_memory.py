"""What Penny remembers about your mistakes."""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from penny_memory import DAY, MOST, StudyMemory  # noqa: E402

NOW = 1_800_000_000.0


def test_the_waits_grow_and_start_again_after_a_mistake(tmp_path):
    m = StudyMemory(tmp_path / "m.json")
    i = m.add("Cells", "What makes energy?", "Mitochondria", now=NOW)
    assert not m.due(now=NOW) and [d["id"] for d in m.due(now=NOW + 601)] == [i]
    at = NOW + 601
    for wait in (DAY, 3 * DAY, 7 * DAY, 16 * DAY, 35 * DAY, 77 * DAY):
        m.result(i, True, now=at)
        assert not m.due(now=at + wait - 5) and m.due(now=at + wait + 5)
        at += wait + 5
    m.result(i, False, now=at)
    assert m.due(now=at + 601)[0]["times_wrong"] == 2


def test_the_same_question_is_kept_once_and_survives_a_restart(tmp_path):
    m = StudyMemory(tmp_path / "m.json")
    assert m.add("A", "What is H2O?", "Water", now=NOW) == m.add("A", "what is  h2o", "Water", "said air", now=NOW + 5)
    again = StudyMemory(tmp_path / "m.json")
    assert again.due(now=NOW + 700)[0]["mistake"] == "said air" and again.summary(NOW)["total"] == 1


def test_a_broken_file_is_set_aside(tmp_path):
    (tmp_path / "m.json").write_text("{oops")
    m = StudyMemory(tmp_path / "m.json")
    assert m.due(now=NOW) == [] and (tmp_path / "m.broken").exists()


def test_many_threads_and_the_limit(tmp_path, monkeypatch):
    m = StudyMemory(tmp_path / "m.json")
    monkeypatch.setattr(m, "save", lambda: None)
    threads = [threading.Thread(target=lambda k=k: [m.add("T", f"q {k} {i}", "a", now=NOW + i) for i in range(260)]) for k in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(m.items) == MOST


def test_order_streak_weak_topics_and_forgetting(tmp_path):
    m = StudyMemory(tmp_path / "m.json")
    m.add("Maths", "b", "2", now=NOW + 50)
    m.add("History", "a", "1", now=NOW)
    m.add("History", "a", "1", now=NOW + 10)
    m.add("History", "c", "3", now=NOW + DAY)
    assert [d["question"] for d in m.due(now=NOW + 2 * DAY)] == ["a", "b", "c"]
    s = m.summary(NOW + DAY)
    assert s["streak_days"] == 2 and s["weak_topics"][0] == "History"
    assert m.forget("histor") == 2 and m.summary(NOW)["total"] == 1
