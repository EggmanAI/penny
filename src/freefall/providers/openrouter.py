"""OpenRouter: one key, most models. Any model id OpenRouter lists works,
e.g. openrouter:google/gemini-3.1-flash-lite or openrouter:qwen/qwen2.5-vl-72b-instruct."""

from __future__ import annotations

import os
from typing import Sequence

from .base import Frame, Message, ProviderError
from .openai_compatible import OpenAICompatibleProvider


class OpenRouterProvider(OpenAICompatibleProvider):
    vendor = "openrouter"

    def headers(self) -> dict[str, str]:
        if not self._key:
            raise ProviderError("no OpenRouter API key (set OPENROUTER_API_KEY)")
        h = super().headers()
        h["x-title"] = "Penny" if os.environ.get("PENNY_EFFORT") else "Freefall"
        return h

    def payload(self, messages: list[Message], images: Sequence[Frame], max_tokens: int) -> dict:
        p = super().payload(messages, images, max_tokens)
        effort = os.environ.get("PENNY_EFFORT", "").strip().lower()
        claude = self.model.lstrip("~").startswith("anthropic/")
        if effort and claude:  # only Claude has to be told to keep the instructions; the others do it by themselves
            for m in p["messages"]:
                if m["role"] == "system" and isinstance(m["content"], str):
                    m["content"] = [{"type": "text", "text": m["content"], "cache_control": {"type": "ephemeral"}}]
        if effort in ("medium", "high") or effort and claude:  # the newest Claude models cannot stop thinking, only think little
            p["reasoning"] = {"effort": effort}
        else:
            # Keep latency low: no reasoning tokens unless the model requires them.
            p["reasoning"] = {"enabled": False}
        p["usage"] = {"include": True}
        return p


    async def stream(self, messages, *, images=(), tools=(), max_tokens=800):
        """Some models refuse a setting for thinking: then once more without it."""
        begun = False
        try:
            async for piece in super().stream(messages, images=images, tools=tools, max_tokens=max_tokens):
                begun = True
                yield piece
            return
        except ProviderError as exc:
            if begun or not str(exc).startswith("HTTP 400 from "):
                raise
        full = self.payload
        self.payload = lambda *a: {k: v for k, v in full(*a).items() if k != "reasoning"}
        try:
            async for piece in super().stream(messages, images=images, tools=tools, max_tokens=max_tokens):
                yield piece
        finally:
            self.payload = full


async def list_models(base_url: str = "https://openrouter.ai/api/v1") -> list[dict]:
    """Public model list (no key needed)."""
    from ._http import client

    resp = await client(base_url).get(f"{base_url}/models")
    resp.raise_for_status()
    return resp.json().get("data", [])


def create(model: str, config) -> OpenRouterProvider:
    return OpenRouterProvider(model, config.api_key("openrouter"), config.base_url("openrouter"))
