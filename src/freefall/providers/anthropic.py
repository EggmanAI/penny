"""Anthropic Messages API (streaming SSE) over httpx."""

from __future__ import annotations

import os
from typing import AsyncIterator, Sequence

from ._http import sse_json
from .base import Frame, Message, ProviderError, StreamTiming, ToolSpec

API_VERSION = "2023-06-01"


def build_payload(model: str, messages: list[Message], images: Sequence[Frame], max_tokens: int, effort: str = "") -> dict:
    system = "\n\n".join(m.content for m in messages if m.role == "system")
    convo: list[dict] = []
    for m in messages:
        if m.role == "system":
            continue
        convo.append({"role": m.role, "content": [{"type": "text", "text": m.content}]})
    if images:
        if not convo or convo[-1]["role"] != "user":
            convo.append({"role": "user", "content": []})
        blocks = [
            {"type": "image", "source": {"type": "base64", "media_type": f.mime, "data": f.b64()}} for f in images
        ]
        # Images before the text of the last user turn, as Anthropic recommends.
        convo[-1]["content"] = blocks + convo[-1]["content"]
    payload = {"model": model, "max_tokens": max_tokens, "messages": convo, "stream": True}
    if effort in ("low", "medium", "high"):
        # Without it the newest models think at "high": slow, and paid as output.
        payload["output_config"] = {"effort": effort}
        payload["max_tokens"] = max(max_tokens, {"low": 0, "medium": 6000, "high": 12000}[effort])
    if system and effort:
        # Penny's instructions are the same every time: kept for five minutes, they cost a twentieth to a tenth.
        payload["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    elif system:
        payload["system"] = system
    return payload


class AnthropicProvider:
    supports_images = True
    supports_audio_in = False

    def __init__(self, model: str, api_key: str | None, base_url: str):
        self.model = model
        self.name = f"anthropic:{model}"
        self._key = api_key
        self.base_url = base_url
        self.timing = StreamTiming()

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        if not self._key:
            raise ProviderError("no Anthropic API key (set ANTHROPIC_API_KEY)")
        self.timing = StreamTiming()
        headers = {"x-api-key": self._key, "anthropic-version": API_VERSION, "content-type": "application/json"}
        effort = os.environ.get("PENNY_EFFORT", "").strip().lower()
        payload = build_payload(self.model, messages, images, max_tokens, effort=effort)
        while True:
            yielded = False
            try:
                async for ev in sse_json(
                    f"{self.base_url}/messages", headers=headers, payload=payload, timing=self.timing, base_url=self.base_url
                ):
                    kind = ev.get("type")
                    if kind == "content_block_delta":
                        delta = ev.get("delta")
                        if not isinstance(delta, dict):
                            raise ProviderError("Anthropic sent an invalid content block delta")
                        if delta.get("type") != "text_delta":
                            continue
                        text = delta.get("text")
                        if not isinstance(text, str):
                            raise ProviderError("Anthropic sent an invalid content block delta")
                        if text:
                            yielded = True
                            self.timing.mark_token()
                            yield text
                    elif kind == "message_start":
                        usage = ev.get("message", {}).get("usage", {})
                        # "input_tokens" alone leaves out everything that went through the cache.
                        self.timing.cached_tokens = usage.get("cache_read_input_tokens") or 0
                        fresh = usage.get("input_tokens")
                        self.timing.input_tokens = fresh if fresh is None else (
                            fresh + (usage.get("cache_creation_input_tokens") or 0) + self.timing.cached_tokens)
                    elif kind == "message_delta":
                        self.timing.output_tokens = ev.get("usage", {}).get("output_tokens")
                    elif kind == "error":
                        raise ProviderError(f"Anthropic error: {ev.get('error', {}).get('type', 'unknown')}")
                    elif kind == "message_stop":
                        self.timing.mark_done()
                        return
                raise ProviderError("Anthropic stream ended before message_stop")
            except ProviderError as exc:
                if not yielded and "output_config" in payload and str(exc).startswith("HTTP 400 from "):
                    payload.pop("output_config", None)  # an older model
                    payload["max_tokens"] = max_tokens
                    self.timing = StreamTiming()
                    continue
                raise


def create(model: str, config) -> AnthropicProvider:
    return AnthropicProvider(model, config.api_key("anthropic"), config.base_url("anthropic"))
