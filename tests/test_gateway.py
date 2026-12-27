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


def _flaky(monkeypatch, codes):
    import io
    import urllib.error
    calls, slept = [], []

    class R:
        def read(self): return b'{"ok": true}'
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake(req, timeout):
        calls.append(req.full_url)
        code = codes[len(calls) - 1] if len(calls) <= len(codes) else 200
        if code != 200:
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(b'{"error":"oauth_unreachable"}'))
        return R()

    monkeypatch.setattr(gateway.urllib.request, "urlopen", fake)
    monkeypatch.setattr(gateway, "_sleep", slept.append)
    return calls, slept


def test_gateway_5xx_is_retried_until_it_clears(monkeypatch):
    calls, slept = _flaky(monkeypatch, [500, 502])
    assert gateway.call("box", "GET", "/2.0/folders/0") == {"ok": True}
    assert len(calls) == 3 and slept == [5.0, 30.0]


def test_gateway_4xx_is_not_retried(monkeypatch):
    calls, slept = _flaky(monkeypatch, [403])
    with pytest.raises(gateway.GatewayError) as e:
        gateway.call("box", "POST", "/2.0/ai/ask", {})
    assert e.value.status == 403 and len(calls) == 1 and slept == []


def test_gateway_gives_up_after_the_last_wait(monkeypatch):
    calls, slept = _flaky(monkeypatch, [500] * 10)
    with pytest.raises(gateway.GatewayError) as e:
        gateway.call("box", "GET", "/2.0/folders/0")
    assert e.value.status == 500 and len(calls) == 4 and slept == list(gateway.RETRY_WAITS)
