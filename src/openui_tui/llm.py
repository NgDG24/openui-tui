"""Async streaming LLM client for `openui-tui chat` (OpenAI, Anthropic, Ollama, OpenUI)."""

from __future__ import annotations

import json
import os
from typing import AsyncIterator

import httpx


async def stream_openui_completion(
    *,
    provider: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
    api_key: str | None = None,
    base_url: str | None = None,
) -> AsyncIterator[str]:
    """Stream text chunks from an LLM provider configured with the OpenUI Lang system prompt."""
    prov = provider.lower()

    if prov == "anthropic":
        key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        url = (base_url or "https://api.anthropic.com").rstrip("/") + "/v1/messages"
        headers = {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model or "claude-sonnet-4-20250514",
            "max_tokens": 4096,
            "system": system_prompt,
            "messages": messages,
            "stream": True,
        }
        async with httpx.AsyncClient(timeout=90.0) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data_str = line[6:].strip()
                    if data_str == "[DONE]":
                        break
                    evt = json.loads(data_str)
                    if evt.get("type") == "content_block_delta":
                        delta = evt.get("delta", {})
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield delta["text"]
        return

    # OpenAI-compatible (openai, ollama, openui)
    if prov == "ollama":
        url = (base_url or "http://localhost:11434/v1").rstrip("/") + "/chat/completions"
        key = api_key or "ollama"
        mdl = model or "llama3.2"
    elif prov == "openui":
        url = (base_url or os.environ.get("OPENUI_BASE_URL", "https://api.thesys.dev/v1")).rstrip("/") + "/chat/completions"
        key = api_key or os.environ.get("OPENUI_API_KEY", "")
        mdl = model or "gpt-4o-mini"
    else:
        url = (base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
        key = api_key or os.environ.get("OPENAI_API_KEY", "")
        mdl = model or "gpt-4o-mini"

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {
        "model": mdl,
        "messages": [{"role": "system", "content": system_prompt}, *messages],
        "stream": True,
    }
    async with httpx.AsyncClient(timeout=90.0) as client:
        async with client.stream("POST", url, headers=headers, json=payload) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data_str = line[6:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                    delta = chunk["choices"][0]["delta"].get("content")
                    if delta:
                        yield delta
                except Exception:
                    continue
