# penny_memory.py - what you got wrong, and when to ask it again: soon at first, then with longer and longer breaks.
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

DAY = 86400
WAITS = (600, DAY, 3 * DAY, 7 * DAY, 16 * DAY, 35 * DAY)
MOST, LONGEST = 1000, 400


def same(question):
    return re.sub(r"[\W_]+", " ", question.lower()).strip()


class StudyMemory:
    def __init__(self, path):
        self.path, self.lock = Path(path), threading.RLock()
        self.items, self.days = [], []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [i for i in data["items"] if {"id", "question", "answer", "due"} <= i.keys()]
            self.days = [int(d) for d in data.get("days", [])]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            try:
                os.replace(self.path, self.path.with_suffix(".broken"))
            except OSError:
                pass

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        spare = self.path.with_suffix(".new")
        spare.write_text(json.dumps({"items": self.items, "days": self.days[-400:]}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(spare, self.path)

    def add(self, topic, question, answer, mistake="", now=None):
        now = time.time() if now is None else now
        topic, question, answer, mistake = (" ".join(str(t).split())[:LONGEST] for t in (topic, question, answer, mistake))
        with self.lock:
            item = next((i for i in self.items if same(i["question"]) == same(question)), None)
            if item is None:
                item = {"id": uuid.uuid4().hex[:6], "times_wrong": 0}
                self.items.append(item)
            item.update(topic=topic or item.get("topic", ""), question=question, answer=answer,
                        mistake=mistake or item.get("mistake", ""), step=0, due=now + WAITS[0])
            item["times_wrong"] += 1
            if len(self.items) > MOST:
                self.items.remove(max(self.items, key=lambda i: (i["step"], i["due"])))
            self.studied(now)
            self.save()
            return item["id"]

    def due(self, limit=5, topic=None, now=None):
        now = time.time() if now is None else now
        with self.lock:
            found = [i for i in self.items if i["due"] <= now and (not topic or topic.lower() in i["topic"].lower())]
            found.sort(key=lambda i: i["due"])
            return [{k: i.get(k, "") for k in ("id", "topic", "question", "answer", "mistake", "times_wrong")} for i in found[:limit]]

    def result(self, id, correct, now=None):
        now = time.time() if now is None else now
        with self.lock:
            item = next((i for i in self.items if i["id"] == id), None)
            if item is None:
                return
            if correct:
                item["step"] += 1
                step = item["step"]
                item["due"] = now + (WAITS[step] if step < len(WAITS) else WAITS[-1] * 2.2 ** (step - len(WAITS) + 1))
            else:
                item["step"], item["due"] = 0, now + WAITS[0]
                item["times_wrong"] += 1
            self.studied(now)
            self.save()

    def studied(self, now):
        day = int((now - time.timezone) // DAY)
        if day not in self.days:
            self.days.append(day)

    def summary(self, now=None):
        now = time.time() if now is None else now
        with self.lock:
            weak = {}
            for i in self.items:
                if i["topic"]:
                    weak[i["topic"]] = weak.get(i["topic"], 0) + i["times_wrong"]
            today, streak = int((now - time.timezone) // DAY), 0
            at = today if today in self.days else today - 1
            while at in self.days:
                streak, at = streak + 1, at - 1
            return {"total": len(self.items), "due": sum(i["due"] <= now for i in self.items),
                    "weak_topics": sorted(weak, key=weak.get, reverse=True)[:5], "streak_days": streak}

    def forget(self, words):
        with self.lock:
            keep = [i for i in self.items if words.lower() not in (i["topic"] + " " + i["question"]).lower()]
            gone = len(self.items) - len(keep)
            if gone:
                self.items = keep
                self.save()
            return gone
