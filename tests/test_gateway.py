import os
import re
from pathlib import Path

import pytest

from adjuster import gateway

ROOT = Path(__file__).resolve().parent.parent


def test_unknown_service_is_refused():
    with pytest.raises(gateway.GatewayError):
        gateway.call("stripe", "GET", "/")


def test_no_credentials_in_source():
    pat = re.compile(r"(sk-[A-Za-z0-9]{16,}|Bearer\s+[A-Za-z0-9._-]{16,}|am_[A-Za-z0-9]{20,})")
    for f in list((ROOT / "adjuster").rglob("*.py")) + list((ROOT / "policies").rglob("*.json")):
        assert not pat.search(f.read_text(encoding="utf-8")), f


def test_calls_never_send_authorization_header(monkeypatch):
    seen = {}

    class R:
        status = 200
        def read(self): return b"{}"
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake(req, timeout):
        seen.update({k.lower(): v for k, v in req.header_items()})
        return R()

    monkeypatch.setattr(gateway.urllib.request, "urlopen", fake)
    gateway.call("box", "GET", "/2.0/folders/0")
    assert "authorization" not in seen
