"""Calls to outside services, all through the Sprites connector gateway.

No API key exists in this code or on the Sprite: the gateway recognises the
calling Sprite and attaches the stored credential. Connector IDs are not
secrets (they are useless outside a Sprite the connector's policy allows).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

# Sprites 2 gateway; Sprites 1 used https://api.sprites.dev/v1/gateway
GATEWAY = os.environ.get("ADJUSTER_GATEWAY", "http://sprite.internal/v1/gateway")

CONNECTORS = {
    "box": os.environ.get("ADJUSTER_BOX", "box/6XfQ8yQYDbdfhV2kgsmKoA"),
    "agentmail": os.environ.get("ADJUSTER_AGENTMAIL", "agentmail/Z-qKSX_PzzNud4FO3iIvXA"),
    "llm": os.environ.get("ADJUSTER_LLM", "custom_api/VRPrYkHmKZ6HILznRLwLBw"),
}


class GatewayError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"gateway {status}: {body[:300]}")
        self.status = status
        self.body = body


def call(service: str, method: str, path: str, body=None, timeout: float = 60,
         raw: bool = False, headers: dict | None = None):
    conn = CONNECTORS.get(service)
    if not conn:
        raise GatewayError(0, f"connector for {service} not configured")
    hdrs = {"Accept": "application/json", **(headers or {})}
    data = None
    if body is not None:
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        else:
            data = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(f"{GATEWAY}/{conn}{path}", data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = r.read()
    except urllib.error.HTTPError as e:
        raise GatewayError(e.code, e.read().decode("utf-8", "replace")) from None
    if raw:
        return payload
    return json.loads(payload) if payload else None
