# penny_models.py - Easy model setup: live provider model lists, effort, 3-part test, plain errors.
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

from penny_settings import HERE, PLANS

NO_WINDOW = 0x08000000

# Providers shown on the Model page, in friendly order.
PROVIDERS = tuple(p for p in (
    {
        "id": "openrouter",
        "name": "OpenRouter (easiest)",
        "kind": "key",
        "needs": "Penny works best with Claude, and this is the easiest way to get it. Click Connect and sign in: no key to copy. You pay for what you use. GPT, Gemini and others can be picked with the same account, but are less tested.",
        "default_model": "anthropic/claude-sonnet-5.5",
        "key_var": "OPENROUTER_API_KEY",
        "link": "https://openrouter.ai/credits",
        "effort": True,
    },
    {
        "id": "anthropic",
        "name": "Anthropic (API key)",
        "kind": "key",
        "needs": "Pay for what you use directly with an Anthropic API key.",
        "default_model": "claude-sonnet-5-5",
        "key_var": "ANTHROPIC_API_KEY",
        "link": "https://console.anthropic.com/settings/keys",
        "effort": True,
    },
    {
        "id": "openai",
        "name": "OpenAI (API key)",
        "kind": "key",
        "needs": "Pay for what you use directly with an OpenAI API key.",
        "default_model": "gpt-6.1-terra",
        "key_var": "OPENAI_API_KEY",
        "link": "https://platform.openai.com/api-keys",
        "effort": True,
    },
    {
        "id": "gemini",
        "name": "Google Gemini (API key)",
        "kind": "key",
        "needs": "Google AI Studio offers a free tier key to start.",
        "default_model": "gemini-3.8-flash",
        "key_var": "GEMINI_API_KEY",
        "link": "https://aistudio.google.com/apikey",
        "effort": True,
    },
    {
        "id": "ollama",
        "name": "Ollama (on this PC)",
        "kind": "local",
        "needs": "Free and private on your own computer. Pick a model that can see pictures.",
        "default_model": "qwen3.5:9b",
        "key_var": None,
        "link": "https://ollama.com/download",
        "effort": False,
    },
    {
        "id": "openai-compatible",
        "name": "Custom model",
        "kind": "custom",
        "needs": "Any OpenAI-compatible server: LM Studio, vLLM, Groq, Together, or a company server.",
        "default_model": "",
        "key_var": "OPENAI_COMPATIBLE_API_KEY",
        "link": "https://lmstudio.ai",
        "effort": False,
    },
) if p["kind"] != "cli" or p["id"] in PLANS)

BUILTIN_MODELS: dict[str, list[str]] = {
    "anthropic": ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"],
    "openai": ["gpt-6.1-terra", "gpt-6.2-sol", "gpt-6-luna"],
    "gemini": ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.5-flash-lite"],
    "openrouter": [
        "anthropic/claude-sonnet-5.5",
        "anthropic/claude-haiku-5.5",
        "openai/gpt-6.1-terra",
        "openai/gpt-6-luna",
        "google/gemini-3.8-flash",
        "google/gemini-3.5-flash-lite",
        "google/gemma-4-31b-it:free",
    ],
    "ollama": ["qwen3.5:9b", "qwen2.5vl:7b", "llama3.2-vision:11b"],
    "openai-compatible": [],
}

EFFORT_CAPABLE = {p["id"] for p in PROVIDERS if p["effort"]}

EFFORT_LEVELS = (
    ("low", "Fast", "Quickest replies, fewest tokens."),
    ("medium", "Balanced", "More careful thinking, moderate tokens."),
    ("high", "Deep", "Most thorough and detailed, slower and uses more tokens."),
)


def provider_meta(vendor: str) -> dict[str, Any]:
    v = (vendor or PROVIDERS[0]["id"]).lower()
    if v == "codex":
        v = "chatgpt"
    for p in PROVIDERS:
        if p["id"] == v:
            return p
    return PROVIDERS[0]


# ------------------------------------------------------- live model list fetching
def fetch_models(vendor: str, api_key: str = "", base_url: str = "") -> tuple[list[str], str]:
    """Return (model_ids, source_note) from the provider API, falling back to built-in list."""
    v = (vendor or PROVIDERS[0]["id"]).lower()
    fallback = list(BUILTIN_MODELS.get(v, []))
    try:
        if v == "ollama":
            url = (base_url or "http://127.0.0.1:11434").rstrip("/")
            if url.endswith("/v1"):
                url = url[:-3]
            r = httpx.get(f"{url}/api/tags", timeout=4.0, trust_env=False)
            if r.status_code == 200:
                names = [str(m.get("name", "")).strip() for m in r.json().get("models", []) if m.get("name")]
                if names:
                    return names, f"{len(names)} model{'s' if len(names) != 1 else ''} on this PC"
            return fallback, "Ollama not running — showing suggested models"

        if v == "openai-compatible":
            url = (base_url or "").strip().rstrip("/")
            if not url:
                return [], "Enter a server address to load its models"
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            r = httpx.get(f"{url}/models", headers=headers, timeout=5.0)
            if r.status_code == 200:
                data = r.json().get("data") or []
                names = [str(m.get("id", "")).strip() for m in data if isinstance(m, dict) and m.get("id")]
                if names:
                    return names[:60], f"{len(names)} models from server"
            return [], "Could not load models from that address — pick Other… to type one"

        if v == "openrouter":
            r = httpx.get("https://openrouter.ai/api/v1/models", timeout=6.0)
            if r.status_code == 200:
                data = r.json().get("data") or []
                vision = []
                for m in data:
                    mid = str(m.get("id", "")).strip()
                    arch = m.get("architecture") or {}
                    inputs = arch.get("input_modalities") or []
                    mod = str(arch.get("modality") or "")
                    if mid and ("image" in inputs or "image" in mod):
                        vision.append(mid)
                if vision:
                    top = [m for m in fallback if m in vision]
                    rest = [m for m in vision if m not in top]
                    return (top + rest)[:80], f"Loaded {len(vision)} vision models from OpenRouter"
            return fallback, "Using built-in list"

        if v == "anthropic" and api_key:
            r = httpx.get(
                "https://api.anthropic.com/v1/models",
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
                timeout=6.0,
            )
            if r.status_code == 200:
                names = [str(m.get("id", "")).strip() for m in r.json().get("data", []) if m.get("id")]
                if names:
                    return names[:40], f"Loaded {len(names)} models from Anthropic"

        if v == "openai" and api_key:
            r = httpx.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=6.0,
            )
            if r.status_code == 200:
                raw = [str(m.get("id", "")).strip() for m in r.json().get("data", []) if m.get("id")]
                keep = [
                    m for m in raw
                    if re.match(r"^(?:gpt-|o\d|chatgpt-)", m)
                    and not any(bad in m for bad in ("audio", "realtime", "tts", "transcribe", "search", "instruct", "embed"))
                ]
                keep.sort(reverse=True)
                if keep:
                    return keep[:40], f"Loaded {len(keep)} models from OpenAI"

        if v == "gemini" and api_key:
            r = httpx.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                headers={"x-goog-api-key": api_key},
                timeout=6.0,
            )
            if r.status_code == 200:
                names = []
                for m in r.json().get("models", []):
                    methods = m.get("supportedGenerationMethods") or []
                    mid = str(m.get("name", "")).removeprefix("models/")
                    if "generateContent" in methods and mid.startswith("gemini-") and "embedding" not in mid and "tts" not in mid:
                        names.append(mid)
                if names:
                    names.sort(reverse=True)
                    return names[:40], f"Loaded {len(names)} models from Google"
    except Exception:
        pass
    if v in ("claudecode", "chatgpt"):
        return fallback, "Built-in list (pick Other… to type another model)"
    return fallback, "Built-in list (paste a key and click Refresh list to load all models)"


# ------------------------------------------------------- 3-check model tester
_TEST_SCRIPT = r"""
import asyncio, io, json, sys, time
from PySide6.QtCore import QBuffer, QIODevice, QPointF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from freefall.commands import Command, LineParser
from freefall.config import load_config
from freefall.providers import Message, get_provider
from freefall.types import Frame

def make_test_jpeg() -> bytes:
    app = QGuiApplication.instance() or QGuiApplication([])
    img = QImage(160, 120, QImage.Format_RGB32)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor("#b81d24"))
    p.setBrush(QColor("#e53935"))
    p.drawEllipse(QPointF(80, 60), 38, 38)
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPEG", 90)
    return bytes(buf.data())

async def ask(p, system, user, images=(), max_tokens=250):
    text = ""
    async for chunk in p.stream([Message("system", system), Message("user", user)], images=images, max_tokens=max_tokens):
        text += chunk
    return text.strip()

async def run():
    spec = sys.argv[1]
    t0 = time.perf_counter()
    p = get_provider(spec, load_config())
    out = {"answers": False, "vision": False, "format": False, "seconds": 0.0, "error": ""}
    try:
        # 1. Basic reply
        r1 = await asyncio.wait_for(ask(p, "Answer in one word.", "Say: ready", max_tokens=80), 35)
        if not r1:
            out["error"] = "The model returned an empty reply."
            return out
        out["answers"] = True

        # 2. Vision check: red circle on white background
        try:
            frame = Frame(jpeg=make_test_jpeg(), width=160, height=120, t=0.0)
            r2 = await asyncio.wait_for(
                ask(p, "Describe what you see in 5 words.", "What shape and colour is in this picture?", images=[frame], max_tokens=80),
                35,
            )
            low = r2.lower()
            out["vision"] = any(w in low for w in ("red", "circle", "dot", "ball", "round", "crimson", "scarlet"))
        except Exception:
            out["vision"] = False

        # 3. Penny command format check: one say line and one tiny figure
        try:
            r3 = await asyncio.wait_for(
                ask(
                    p,
                    'Reply ONLY with Penny commands: one line `say "Hi!"` and one tiny figure:\n'
                    'figure 40 40 200 120 "Dot"\n<circle cx="100" cy="60" r="24" fill="#ffc636"/>\nend',
                    "Greet me and draw a small yellow dot.",
                    max_tokens=220,
                ),
                35,
            )
            seen = []
            lp = LineParser(width=1280, height=720, on_figure=lambda w, d: seen.append((w, d)))
            cmds = lp.feed(r3 + "\n") + lp.flush()
            has_say = any(isinstance(c, Command) and c.verb == "say" for c in cmds)
            has_fig = any(w == "start" for w, _ in seen) and any(w == "part" for w, _ in seen)
            out["format"] = has_say and has_fig
        except Exception:
            out["format"] = False
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"[:260]
    finally:
        out["seconds"] = round(time.perf_counter() - t0, 1)
        if hasattr(p, "aclose"):
            try:
                await p.aclose()
            except Exception:
                pass
    return out

res = asyncio.run(run())
print("PENNY_TEST_JSON:" + json.dumps(res))
"""


def summarize_test(res: dict[str, Any]) -> str:
    """Turn 3-check test results into one plain, friendly sentence with speed."""
    sec = f" ({res.get('seconds', 0):.1f} s)" if res.get("seconds") else ""
    if not res.get("answers"):
        msg, _ = friendly_error(res.get("error") or "The model didn't answer.")
        return msg
    vis, fmt = bool(res.get("vision")), bool(res.get("format"))
    if vis and fmt:
        return f"Works great — answers, sees your screen, and follows Penny's drawing format!{sec}"
    if not vis and fmt:
        return f"Works, but it can't see your screen{sec}."
    if vis and not fmt:
        return f"Works and sees your screen, but didn't follow Penny's drawing format{sec}."
    return f"Answers, but can't see your screen or follow Penny's drawing format{sec}."


def test_model_full(spec: str, env: dict[str, str]) -> dict[str, Any]:
    """Run the 3-check model test in an isolated subprocess with offscreen Qt."""
    run_env = {
        **os.environ,
        **env,
        "PYTHONUTF8": "1",
        "QT_QPA_PLATFORM": "offscreen",
        "PENNY_EFFORT": "low",
    }
    try:
        done = subprocess.run(
            [str(HERE / ".venv/Scripts/python.exe"), "-c", _TEST_SCRIPT, spec],
            cwd=HERE,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=run_env,
            creationflags=NO_WINDOW,
            timeout=115,
        )
    except subprocess.TimeoutExpired:
        res = {"answers": False, "vision": False, "format": False, "seconds": 0.0, "error": "timeout"}
        res["message"] = summarize_test(res)
        return res

    for line in reversed((done.stdout or "").splitlines()):
        if line.startswith("PENNY_TEST_JSON:"):
            try:
                res = json.loads(line.split("PENNY_TEST_JSON:", 1)[1])
                res["message"] = summarize_test(res)
                return res
            except ValueError:
                pass
    lines = [ln for ln in ((done.stderr or "") + "\n" + (done.stdout or "")).splitlines() if ln.strip()]
    err = lines[-1][:240] if lines else "No answer from model"
    res = {"answers": False, "vision": False, "format": False, "seconds": 0.0, "error": err}
    res["message"] = summarize_test(res)
    return res


# ------------------------------------------------------- friendly runtime errors
def friendly_error(raw: str) -> tuple[str, str]:
    """Turn a raw provider/CLI error into (one plain spoken sentence, Home window page). Zero error codes."""
    text = (raw or "").lower()
    if re.search(r"\b(?:hit|reached) your\b.*\blimit\b|usage limit", text):
        when = re.search(r"resets?\s+(?:at\s+)?(.{2,24}?)(?:\s*\(|$|\])", raw or "", re.I)
        return ("You've used up your plan's limit for now." + (f" It works again at {when.group(1).strip()}." if when else ""), "")
    if any(w in text for w in ("claude code", "find a trusted claude", "claude cli", "freefall_claude_bin")) and any(
        w in text for w in ("not find", "missing", "install", "not found")
    ):
        return ("Claude Code isn't installed on this PC yet — click Connect Claude to set it up.", "model")
    if any(w in text for w in ("codex",)) and any(w in text for w in ("not find", "missing", "install", "not found")):
        return ("The Codex app isn't installed on this PC yet — let's check your model setup.", "model")
    if any(w in text for w in ("unauthorized", "invalid_api_key", "invalid api key", "authentication", "not logged in", "signed out", "login", "not authorized", "oauth", "401", "403", "no anthropic api key", "no openai api key", "no gemini api key", "no openrouter api key")):
        return ("You're signed out or your model key wasn't accepted — let's reconnect your model.", "model")
    if any(w in text for w in ("credit", "billing", "insufficient_quota", "quota", "balance", "payment", "402", "rate_limit", "rate limit", "too many requests", "429")):
        return ("Your model account is out of credit or hit its limit — you can check or pick another model here.", "model")
    if any(w in text for w in ("model_not_found", "not found", "unknown model", "does not exist", "404")):
        return ("That model name wasn't found — pick another one from the list.", "model")
    if any(w in text for w in ("connect", "dns", "getaddrinfo", "network", "timed out", "timeout", "unreachable", "offline", "connection refused")):
        return ("I can't reach your model right now — check your internet or make sure your local server is running.", "model")
    return ("Your model couldn't answer right now — let's check your model settings.", "model")
