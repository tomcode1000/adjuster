"""DeepSeek through the Sprites gateway (OpenAI-compatible chat API)."""

from __future__ import annotations

import json
import os

from . import gateway

MODEL = os.environ.get("ADJUSTER_MODEL", "deepseek-flash")


def chat_json(system: str, user: str, max_tokens: int = 500) -> dict:
    body = {"model": MODEL, "temperature": 0, "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    r = gateway.call("llm", "POST", "/chat/completions", body, timeout=90)
    return json.loads(r["choices"][0]["message"]["content"])
