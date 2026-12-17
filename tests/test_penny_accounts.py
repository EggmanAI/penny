"""Penny with other people's own accounts: one-click connect, keys, long lessons, kept instructions, web search."""

import asyncio
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

import penny_connect  # noqa: E402
import penny_lookup  # noqa: E402
import penny_models  # noqa: E402
import penny_settings  # noqa: E402
from freefall.providers import Message, ProviderError  # noqa: E402
from freefall.providers import anthropic, openai_compatible, openrouter  # noqa: E402

TALK = [Message("system", "the instructions"), Message("user", "hi")]


# ---------------------------------------------------------------- connecting
def browser(answer, seen):
    """Somebody who signs in: goes back to the address the page was given."""
    def open_page(url):
        asked = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        seen.update(asked)

        def back():
            for said in answer(asked):
                seen.setdefault("pages", []).append(httpx.get(asked["callback_url"], params=said, timeout=5, trust_env=False).status_code)

        threading.Thread(target=back, daemon=True).start()
        return True
    return open_page


def test_one_click_gives_a_key(monkeypatch):
    seen, sent = {}, {}

    def post(url, json, timeout):
        sent.update(json, url=url)
        return SimpleNamespace(status_code=200, json=lambda: {"key": "sk-or-test"})

    monkeypatch.setattr(penny_connect.httpx, "post", post)
    # A stranger's page with the wrong secret is turned away; the real one counts.
    key, wrong = penny_connect.connect(browser(lambda a: [{"code": "evil", "state": "guess"}, {"code": "c1", "state": a["state"]}], seen), wait=10)
    assert (key, wrong) == ("sk-or-test", "")
    until = time.time() + 3
    while len(seen["pages"]) < 2 and time.time() < until:
        time.sleep(0.01)
    assert seen["pages"] == [400, 200]
    import base64
    import hashlib
    proof = base64.urlsafe_b64encode(hashlib.sha256(sent["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    assert proof == seen["code_challenge"] and sent["code"] == "c1" and sent["code_verifier"] not in str(seen)
    assert seen["callback_url"].startswith("http://localhost:") and float(seen["limit"]) <= 10


def test_saying_no_or_giving_up(monkeypatch):
    assert penny_connect.connect(browser(lambda a: [{"error": "access_denied"}], {}), wait=10)[0] == ""
    assert "too long" in penny_connect.connect(lambda url: True, wait=0.1)[1]
    assert penny_connect.connect(lambda url: True, stop=lambda: True)[1] == "Stopped."


# ---------------------------------------------------------------- the engine
def test_claude_by_key_thinks_little_and_keeps_the_instructions():
    p = anthropic.build_payload("claude-sonnet-5-5", TALK, [], 8000, effort="low")
    assert p["output_config"] == {"effort": "low"} and "thinking" not in p and p["max_tokens"] == 8000
    assert p["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert anthropic.build_payload("claude-sonnet-5-5", TALK, [], 600)["system"] == "the instructions"  # Freefall by itself: as before


def test_openrouter_marks_the_instructions_only_for_claude(monkeypatch):
    monkeypatch.setenv("PENNY_EFFORT", "low")
    claude = openrouter.OpenRouterProvider("anthropic/claude-sonnet-5.5", "k", "https://x").payload(TALK, [], 8000)
    gemini = openrouter.OpenRouterProvider("google/gemini-3.8-flash", "k", "https://x").payload(TALK, [], 8000)
    assert claude["messages"][0]["content"][0]["cache_control"] and claude["reasoning"] == {"effort": "low"}
    assert gemini["messages"][0]["content"] == "the instructions" and gemini["reasoning"] == {"enabled": False}


def test_a_model_that_refuses_the_setting_still_answers(monkeypatch):
    monkeypatch.setenv("PENNY_EFFORT", "low")
    tries = []

    async def sse(url, headers, payload, timing, base_url):
        tries.append("reasoning" in payload)
        if "reasoning" in payload:
            raise ProviderError("HTTP 400 from x: no reasoning here")
        yield {"choices": [{"delta": {"content": 'say "hi"'}}]}

    monkeypatch.setattr(openai_compatible, "sse_json", sse)

    async def go():
        return "".join([t async for t in openrouter.OpenRouterProvider("a/b", "k", "https://x").stream(TALK, max_tokens=50)])

    assert asyncio.run(go()) == 'say "hi"' and tries == [True, False]


def test_a_lesson_is_not_cut_off():
    assert "max(cfg.max_tokens, 8000) if args.warm" in (ROOT / "src/freefall/cli.py").read_text(encoding="utf8")


# ------------------------------------------------------------------- the web
@pytest.mark.parametrize("spec, reply, tool", [
    ("anthropic:claude-sonnet-5-5", {"content": [{"type": "server_tool_use"}, {"type": "text", "text": "It is 12 degrees. Sources: x"}]}, "web_search"),
    ("openai:gpt-6.1-terra", {"output": [{"type": "web_search_call"}, {"type": "message", "content": [{"type": "output_text", "text": "It is 12 degrees."}]}]}, "web_search"),
    ("openrouter:google/gemini-3.8-flash", {"output": [{"type": "message", "content": [{"type": "output_text", "text": "**It** is 12 degrees ([bbc](https://b.c))."}]}]}, "openrouter:web_search"),
    ("gemini:gemini-3.8-flash", {"candidates": [{"content": {"parts": [{"text": "It is 12 degrees."}]}}]}, "google_search"),
])
def test_every_maker_can_search(spec, reply, tool):
    asked = {}

    def post(url, headers, json, timeout):
        asked.update(url=url, body=str(json))
        return SimpleNamespace(status_code=200, json=lambda: reply)

    answer = penny_lookup.search(spec, "weather?", {}, post)
    assert answer.startswith("It is 12 degrees") and "http" not in answer and "Source" not in answer and "*" not in answer
    assert tool in asked["body"] and asked["url"].startswith("https://")


def test_an_older_claude_gets_the_older_search():
    tools = []

    def post(url, headers, json, timeout):
        tools.append(json["tools"][0]["type"])
        return SimpleNamespace(status_code=400 if len(tools) == 1 else 200, json=lambda: {"content": [{"type": "text", "text": "Yes."}]})

    assert penny_lookup.search("anthropic:claude-old", "?", {}, post) == "Yes." and tools == ["web_search_20260318", "web_search_20250305"]
    with pytest.raises(penny_lookup.NoSearch):
        penny_lookup.search("ollama:qwen", "?", {}, post)


# ------------------------------------------------------------- what is offered
def test_plans_are_offered_only_where_they_may_be():
    ids = [p["id"] for p in penny_models.PROVIDERS]
    assert {"openrouter", "anthropic", "openai", "gemini", "ollama"} <= set(ids)
    assert {i for i in ids if i in ("claudecode", "chatgpt")} == penny_settings.PLANS
    if not penny_settings.PLANS:  # the version for everybody
        assert ids[0] == "openrouter" and penny_settings.MODELS[0][2].startswith("openrouter:")
    for p in penny_models.PROVIDERS:
        if p["kind"] == "key":
            assert p["default_model"] in penny_models.BUILTIN_MODELS[p["id"]]
