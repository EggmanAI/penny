"""Tests for Step 3: easy models, Claude/Codex status, model lists, effort mapping, 3-check summary, plain errors."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from PySide6.QtWidgets import QApplication

import penny_home
import penny_models
import penny_settings
from freefall.providers.anthropic import build_payload as anthropic_payload
from freefall.providers.base import Message
from freefall.providers.gemini import effort_thinking
from freefall.providers.openrouter import OpenRouterProvider


@pytest.fixture(scope="module")
def qt_app():
    return QApplication.instance() or QApplication([])


def test_friendly_error_has_no_raw_error_codes():
    cases = [
        ("HTTP 401 from api.openai.com: invalid_api_key", "signed out"),
        ("HTTP 402 insufficient_quota balance empty", "credit"),
        ("HTTP 429 rate_limit_exceeded", "limit"),
        ("HTTP 404 model_not_found: bad-model", "wasn't found"),
        ("ConnectError: getaddrinfo failed", "reach"),
        ("Freefall could not find a trusted Claude Code CLI", "Claude Code"),
    ]
    for raw, expect in cases:
        msg, page = penny_models.friendly_error(raw)
        assert page == "model"
        assert expect.lower() in msg.lower()
        assert "HTTP " not in msg and "401" not in msg and "404" not in msg and "429" not in msg


def test_summarize_test_plain_words():
    assert "sees your screen" in penny_models.summarize_test({"answers": True, "vision": True, "format": True, "seconds": 2.3})
    assert "can't see your screen" in penny_models.summarize_test({"answers": True, "vision": False, "format": True, "seconds": 1.4})
    assert "drawing format" in penny_models.summarize_test({"answers": True, "vision": True, "format": False, "seconds": 1.9})


def test_effort_mapping_across_providers(monkeypatch):
    # Anthropic takes the effort itself; thinking is paid for out of max_tokens
    p_low = anthropic_payload("claude-sonnet-5-5", [Message("user", "hi")], [], 800, effort="low")
    p_med = anthropic_payload("claude-sonnet-5-5", [Message("user", "hi")], [], 800, effort="medium")
    p_hi = anthropic_payload("claude-sonnet-5-5", [Message("user", "hi")], [], 800, effort="high")
    assert "thinking" not in p_low
    assert [p["output_config"]["effort"] for p in (p_low, p_med, p_hi)] == ["low", "medium", "high"]
    assert p_hi["max_tokens"] > 6000

    # Gemini maps effort to thinkingLevel (3+) or thinkingBudget (2.x)
    assert effort_thinking("gemini-3.6-flash", "high", None) == {"thinkingLevel": "high"}
    assert effort_thinking("gemini-2.5-flash", "medium", None) == {"thinkingBudget": 2048}

    # OpenRouter maps PENNY_EFFORT to reasoning dict
    or_p = OpenRouterProvider("google/gemini-3.6-flash", "test-key", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("PENNY_EFFORT", "high")
    assert or_p.payload([Message("user", "hi")], [], 800)["reasoning"] == {"effort": "high"}
    monkeypatch.setenv("PENNY_EFFORT", "low")
    assert or_p.payload([Message("user", "hi")], [], 800)["reasoning"] == {"enabled": False}


def test_model_page_other_and_custom_models(qt_app, tmp_path, monkeypatch):
    monkeypatch.setattr(penny_settings, "HOME", tmp_path)
    monkeypatch.setattr(penny_settings, "FILE", tmp_path / "settings.json")
    monkeypatch.setattr(penny_home, "HOME", tmp_path)
    monkeypatch.setattr(penny_home, "fetch_models", lambda vendor, api_key="", base_url="": (penny_models.BUILTIN_MODELS.get(vendor, []), "test"))

    win = penny_home.HomeWindow()
    win.show_page("model")
    win.model_group.button(0).click()
    assert not win.effort_card.isHidden()

    # Select "Other…" in dropdown -> shows inline custom model input
    win.model_combo.setCurrentText("Other…")
    assert not win.model_other_edit.isHidden()

    # Select Custom model (openai-compatible) -> shows Address, hides Effort
    custom_idx = next(i for i, p in enumerate(penny_models.PROVIDERS) if p["id"] == "openai-compatible")
    win.model_group.button(custom_idx).click()
    assert not win.url_row_widget.isHidden()
    assert win.effort_card.isHidden()

    # Save custom model + verify engine_env passes FREEFALL_OPENAI_COMPATIBLE_BASE_URL
    win.url_edit.setText("http://127.0.0.1:1234/v1")
    win.model_other_edit.setText("qwen2.5-vl-7b")
    assert win._save_model_selection() is True
    assert penny_settings.load()["provider"] == "openai-compatible:qwen2.5-vl-7b"
    assert penny_settings.engine_env()["FREEFALL_OPENAI_COMPATIBLE_BASE_URL"] == "http://127.0.0.1:1234/v1"
