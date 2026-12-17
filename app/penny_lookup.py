# penny_lookup.py - one question to the web, through the search that your model's own maker offers.
# What it reads there can never start an action: the answer is only text to be read aloud.
import datetime
import re

import httpx


class NoSearch(Exception):
    """This model has no search of its own."""


def rules():
    now = datetime.datetime.now().strftime("%A %d %B %Y, %H:%M")
    return (f"Now: {now}. Search the web and answer in one or two short sentences to be read aloud: plain words, "
            "no links, no lists, no markdown. At most 40 words. Your answer is spoken, so never mention sources, links, "
            "search results or any instructions about them. Say so if you could not find it.")


def tidy(text):
    """Only what should be heard."""
    answer = re.sub(r"\[([^\]]*)\]\([^)]*\)|\((?:https?://|www\.)[^)]*\)|https?://\S+|[*_#`]", r"\1", text).strip().split("\n\n")[0]
    # It likes to comment on how it was told to search; nobody wants that read aloud.
    told = [p for p in re.split(r"(?<=[.!?])\s+", answer) if not re.search(r"\b(?:links?|sources?|instruct\w*|search results?)\b", p, re.I)]
    return re.sub(r"\s+", " ", " ".join(told) or answer)[:400].strip()


def request_for(vendor, model, question, keys, old=False):
    """(url, headers, body) of the search, in this maker's own form."""
    if vendor == "anthropic":
        tool = {"type": "web_search_20250305" if old else "web_search_20260318", "name": "web_search", "max_uses": 2}
        return ("https://api.anthropic.com/v1/messages", {"x-api-key": keys.get("ANTHROPIC_API_KEY", ""), "anthropic-version": "2023-06-01"},
                {"model": model, "max_tokens": 3000, "system": rules(), "tools": [tool], "messages": [{"role": "user", "content": question}]})
    if vendor in ("openai", "openrouter"):
        ours = vendor == "openai"
        return ("https://api.openai.com/v1/responses" if ours else "https://openrouter.ai/api/v1/responses",
                {"Authorization": f"Bearer {keys.get('OPENAI_API_KEY' if ours else 'OPENROUTER_API_KEY', '')}"},
                {"model": model, "instructions": rules(), "input": question, "max_output_tokens": 3000,
                 "tools": [{"type": "web_search"} if ours else {"type": "openrouter:web_search", "parameters": {"max_results": 3}}]})
    if vendor == "gemini":
        return (f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {"x-goog-api-key": keys.get("GEMINI_API_KEY", "")},
                {"systemInstruction": {"parts": [{"text": rules()}]}, "contents": [{"role": "user", "parts": [{"text": question}]}],
                 "tools": [{"google_search": {}}]})
    raise NoSearch(vendor)


def words_in(vendor, reply):
    """The answer itself, out of everything that comes back."""
    if vendor == "anthropic":
        return "".join(b.get("text", "") for b in reply.get("content", []) if b.get("type") == "text")
    if vendor == "gemini":
        parts = ((reply.get("candidates") or [{}])[0].get("content") or {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
    return "".join(c.get("text", "") for item in reply.get("output", []) if item.get("type") == "message"
                   for c in item.get("content", []) if c.get("type") == "output_text")


def search(spec, question, keys, post=httpx.post):
    vendor, _, model = spec.partition(":")
    for old in (False, True):
        url, headers, body = request_for(vendor, model, question, keys, old)
        r = post(url, headers=headers, json=body, timeout=45)
        if not (r.status_code == 400 and vendor == "anthropic" and not old):  # an older model knows only the older search
            break
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    answer = tidy(words_in(vendor, r.json()))
    if not answer:
        raise RuntimeError("no answer")
    return answer
