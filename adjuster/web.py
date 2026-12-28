"""The Sprite's website: the pages, the try-it API and the activity feed.

python -m adjuster web  (port 8080, the Sprite's URL)

GET  /                 the pages in web/
POST /api/try          a new try-it code
GET  /api/try/<code>   that code's progress; while a page is open the agent checks
                       its inbox every few seconds for the visitor's email
GET  /api/activity     what the agent did on its own (no order numbers, no addresses)
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import guest
from .state import State

WEB = Path(__file__).resolve().parent.parent / "web"
PORT = int(os.environ.get("PORT", "8080"))
PER_IP_PER_HOUR = 12
POLL_EVERY = 4.0


class Agent:
    """Wires the guest flow to the real connectors; tests swap in fakes."""

    def __init__(self, inbox: str = "", poll=None, state=State):
        self.inbox = inbox or os.environ.get("ADJUSTER_INBOX", "")
        self._poll, self._state = poll, state
        self._lock, self._last = threading.Lock(), 0.0

    def state(self) -> State:
        return self._state()

    def kick(self) -> None:
        """Check the inbox for waiting codes, at most every few seconds, in the background."""
        if time.monotonic() - self._last < POLL_EVERY or not self._lock.acquire(blocking=False):
            return
        self._last = time.monotonic()

        def run():
            try:
                (self._poll or self._real_poll)()
            finally:
                self._lock.release()
        threading.Thread(target=run, daemon=True).start()

    def _real_poll(self) -> None:
        from . import llm, watch
        from .box import Box
        guest.poll(self.state(), Box(), self.inbox, llm.chat_json, watch.PriceSource())


def activity(st: State) -> dict:
    orders = [{"store": o["store"], "item": o["item"], "paid_cents": o["price_paid_cents"],
               "last_day": o["window_end"], "status": o["status"],
               "today_cents": (st.checks(o["id"]) or [{}])[-1].get("price_cents")}
              for o in st.orders() if o["status"] in ("watching", "claim-ready", "closed")]
    ev = st.events(200)
    since = ev[-1]["at"] if ev else None
    wakes = len({e["at"] for e in ev if e["kind"] in ("wake", "morning")})  # one run logs several lines
    return {"orders": orders, "events": ev[:60], "wakeups": wakes, "since": since,
            "watching": sum(1 for o in orders if o["status"] == "watching")}


class Handler(BaseHTTPRequestHandler):
    agent: Agent = Agent()
    server_version = "Adjuster"

    def log_message(self, *a):  # quiet
        pass

    def _json(self, code: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _ip(self) -> str:
        return (self.headers.get("Fly-Client-IP") or self.headers.get("X-Forwarded-For", "").split(",")[0]
                or self.client_address[0]).strip()

    def do_POST(self):
        if self.path.rstrip("/") != "/api/try":
            return self._json(404, {"error": "not found"})
        st = self.agent.state()
        hour_ago = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
        if st.guests_from_ip(self._ip(), hour_ago) >= PER_IP_PER_HOUR:
            return self._json(429, {"error": "Too many codes from this address. Try again in an hour."})
        code = guest.new_code()
        while st.guest(code):
            code = guest.new_code()
        st.add_guest(code, self._ip())
        self._json(200, guest.public(st, code, self.agent.inbox))

    def do_GET(self):
        path = self.path.split("?")[0]
        if m := re.fullmatch(r"/api/try/(ADJ-[A-Z0-9]{4})", path, re.I):
            st = self.agent.state()
            s = guest.public(st, m.group(1).upper(), self.agent.inbox)
            if not s:
                return self._json(404, {"error": "unknown code"})
            if s["status"] == "waiting":
                self.agent.kick()
            return self._json(200, s)
        if path == "/api/activity":
            return self._json(200, activity(self.agent.state()))
        if path == "/health":
            return self._json(200, {"ok": True})
        return self._static(path)

    def _static(self, path: str) -> None:
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        f = (WEB / rel).resolve()
        if WEB.resolve() not in f.parents or not f.is_file():
            return self._json(404, {"error": "not found"})
        data = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send_header("Cache-Control", "public, max-age=300")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve(port: int = PORT, agent: Agent | None = None) -> None:
    if agent:
        Handler.agent = agent
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
