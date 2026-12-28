"""Try it: a visitor emails a receipt with their page's code and watches the agent work.

The website hands out a short code (ADJ-4821). A visitor emails a receipt to the
agent's inbox with that code in the subject. The agent reads it the same way it
reads the owner's receipts, looks up the store's rule, checks today's price, files
the receipt and its answer in Box under Adjuster/Guests/<code>/ and replies.

A guest never feeds the owner's records and never gets a claim filed: the answer
is information only. One reply per email, a few emails per sender per day, and an
email without a live code is left alone.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import PurePath

from . import gateway, policies, receipt
from .box import ROOT_NAME, Box
from .intake import _q, attachment, money, nice, sender
from .state import State, now

CODE_RE = re.compile(r"\bADJ-([A-Z0-9]{4})\b", re.I)
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I
SESSION_TTL = timedelta(hours=2)
PER_SENDER_PER_DAY = 5
STEP_TITLES = {
    "received": "Email received",
    "read": "Read the receipt",
    "rule": "Looked up the store's rule",
    "price": "Checked today's price on the store's site",
    "filed": "Filed it in Box",
    "replied": "Replied to your email",
}


def new_code() -> str:
    return "ADJ-" + "".join(secrets.choice(ALPHABET) for _ in range(4))


def mask(addr: str) -> str:
    name, _, dom = addr.partition("@")
    return (name[:1] + "•••@" + dom) if dom else "•••"


def codes_in(subject: str) -> list[str]:
    return ["ADJ-" + m.upper() for m in CODE_RE.findall(subject or "")]


class Session:
    """One visitor's try-it run, kept in the state database."""

    def __init__(self, st: State, code: str):
        self.st, self.code = st, code
        row = st.guest(code)
        self.data = json.loads(row["data"]) if row else {}

    def step(self, key: str, detail: str = "", t0: float | None = None, done: bool = True, title: str = "",
             link: str = "") -> None:
        steps = [s for s in self.data.setdefault("steps", []) if s["key"] != key]
        steps.append({"key": key, "title": title or STEP_TITLES[key], "detail": detail, "done": done,
                      "ms": int((time.monotonic() - t0) * 1000) if t0 else None, **({"link": link} if link else {})})
        self.data["steps"] = steps
        self.save()

    def save(self, status: str | None = None, **extra) -> None:
        if status:
            self.data["status"] = status
        self.data.update(extra)
        self.st.save_guest(self.code, self.data.get("status", "waiting"), json.dumps(self.data))


def answer_file(st: State, code: str) -> dict | None:
    """The Box file the agent filed as this code's answer: {id, sha1}, or None."""
    g = st.guest(code)
    return (json.loads(g["data"] or "{}").get("answer_file") or None) if g else None


def public(st: State, code: str, inbox: str) -> dict | None:
    row = st.guest(code)
    if not row:
        return None
    d = json.loads(row["data"])
    created = datetime.fromisoformat(row["created_at"])
    status = d.get("status", "waiting")
    if status == "waiting" and datetime.now(timezone.utc) - created > SESSION_TTL:
        status = "expired"
    msg = {"waiting": f"Waiting for your email with {code} in the subject. This page updates by itself.",
           "working": "Working on it…", "done": d.get("summary", "Done."),
           "expired": "This code has expired. Refresh the page for a new one."}[status]
    return {"code": code, "inbox": inbox, "status": status, "steps": d.get("steps", []),
            "result": d.get("result"), "message": msg}


SOURCES = {"json-ld": "the store's product page", "target-weekly-ad": "Target's weekly ad",
           "costco-sale-list": "costco.com and Costco's sale list"}


def _result(o: receipt.Order, p: policies.Policy | None, status: str, end: str, today_cents: int | None,
            today: date, store_url: str = "") -> dict:
    """What the visitor sees, in plain words. Information only, never a claim."""
    end = nice(end)
    fine = "This is what the agent would tell you. It never files anything for a guest."
    if status == "unsupported":
        return {"headline": "Not a store it watches yet", "by": "It watches Costco, Target and Nike.", "fine": fine}
    if status == "needs-info":
        return {"headline": "Missing a detail", "by": "It needs the order number, the price paid, the date and "
                "the product link printed on the receipt.", "fine": fine}
    if status == "too-late":
        return {"headline": "Window closed", "by": f"{p.name}'s window for this purchase closed on {end}.", "fine": fine}
    rule, _src = p.rule_for(date.fromisoformat(o.bought))
    paid = o.price_paid_cents
    item = o.item or "the item"
    if today_cents and today_cents < paid:
        diff = paid - today_cents
        msg = (f"Hello, I bought {item} (order {o.order_no}) on {nice(o.bought)} for {money(paid)}. It is now "
               f"{money(today_cents)} on {store_url or o.url}. Under your price adjustment policy I'd like the "
               f"{money(diff)} difference refunded to my original payment. Thank you.")
        return {"headline": f"{money(diff)} back", "by": f"if you claim by {end}. {p.name} sells it for "
                f"{money(today_cents)} today; you paid {money(paid)}.", "quote": rule, "message": msg,
                "fine": fine, "amount_cents": diff}
    if today_cents:
        return {"headline": "No drop today", "by": f"{p.name} sells it for {money(today_cents)}; you paid "
                f"{money(paid)}. It would check again every morning until {end}.", "quote": rule, "fine": fine}
    return {"headline": "No price today", "by": f"{p.name}'s page didn't give a price today. It would try again "
            f"tomorrow, every morning until {end}.", "quote": rule, "fine": fine}


def reply_text(r: dict, o: receipt.Order) -> str:
    lines = ["Hi, this is Adjuster.", "", f"{r['headline']}: {r['by']}"]
    if r.get("quote"):
        lines += ["", f"The store's rule: \"{r['quote']}\""]
    if r.get("message"):
        lines += ["", "The message you'd send the store:", r["message"]]
    lines += ["", r["fine"], "", "See it on the page: the same code shows every step."]
    return "\n".join(lines) + "\n"


def handle(st: State, box: Box, call, inbox: str, code: str, m: dict, ask, price_of, today: date) -> None:
    """Run one guest email through the agent, step by step, saving progress for the page."""
    s = Session(st, code)
    mid = m.get("message_id") or m.get("id")
    who = sender(m)
    s.save("working", sender=mask(who))
    s.step("received", f"From {mask(who)}: \"{str(m.get('subject') or '')[:80]}\"")

    t0 = time.monotonic()
    full = call("GET", f"/v0/inboxes/{_q(inbox)}/messages/{_q(mid)}")
    text = full.get("text") or receipt.html_to_text(full.get("html") or "") or ""
    files = [(f"email-{code}.txt", f"Subject: {full.get('subject') or ''}\n\n{text}".encode())]
    for a in full.get("attachments") or []:
        fn, aid = a.get("filename") or "", a.get("attachment_id") or ""
        if aid and PurePath(fn.lower()).suffix in (".pdf", ".txt", *receipt.IMAGE_EXT) and (a.get("size") or 0) < 5_000_000:
            try:
                data = attachment(call, inbox, mid, aid)
                files.append((fn, data))
                text += "\n\n" + receipt.extract_text(fn, data)
            except Exception:
                pass
    o = receipt.read(text, ask, today)
    known = policies.match(o.store, o.url)
    o.store = known.key if known else o.store
    s.step("read", ", ".join(x for x in (o.store and o.store.title(), o.item, o.price_paid_cents and
                                       f"paid {money(o.price_paid_cents)}", o.bought and f"on {nice(o.bought)}",
                                       o.order_no and f"order {o.order_no}") if x) or "Couldn't find a receipt in it", t0)

    t0 = time.monotonic()
    p = policies.load().get(o.store)
    end, status = "", "unsupported"
    if p:
        if o.missing():
            status = "needs-info"
        else:
            end = p.window_end(date.fromisoformat(o.bought),
                               date.fromisoformat(o.delivered) if o.delivered else None).isoformat()
            status = "watching" if today <= date.fromisoformat(end) else "too-late"
    s.step("rule", {"unsupported": "Not a store it watches (Costco, Target, Nike).",
                    "needs-info": f"Missing: {', '.join(o.missing())}.",
                    "too-late": f"{p and p.name}: {p and p.window_days} days; closed on {nice(end)}.",
                    "watching": f"{p and p.name}: {p and p.window_days} days; claimable until {nice(end)}."}[status], t0)

    today_cents, src = None, ""
    if status == "watching":
        t0 = time.monotonic()
        try:
            pr, _extra = price_of({"store": o.store, "url": o.url, "price_paid_cents": o.price_paid_cents,
                                   "bought": o.bought, "window_end": end})
            today_cents, src = pr.cents, pr.source
        except Exception:
            pass
        s.step("price", (f"{money(today_cents)} today, from {SOURCES.get(src, src)}" if today_cents
                         else "The store's page didn't give a price today."), t0)
    else:
        s.step("price", "Skipped: nothing to check.", done=True)

    r = _result(o, p, status, end, today_cents, today)
    t0 = time.monotonic()
    folder = box.ensure_folder(code, box.ensure_folder("Guests", box.ensure_path(ROOT_NAME)))
    for fn, data in files:
        box.upload(folder, fn, data)
    up = box.upload(folder, "answer.txt", reply_text(r, o).encode())
    s.save(answer_file={"id": up["id"], "sha1": up["sha1"]})  # the page can read it back from Box
    s.step("filed", f"Adjuster/Guests/{code}: the email, its receipt and the answer. Box sha1 {up['sha1'][:8]}…", t0,
           link=f"api/try/{code}/answer")

    t0 = time.monotonic()
    call("POST", f"/v0/inboxes/{_q(inbox)}/messages/{_q(mid)}/reply", {"text": reply_text(r, o)})
    s.step("replied", f"Sent to {mask(who)}.", t0)
    s.save("done", result=r, summary=f"Done. {r['headline']}.")


def poll(st: State, box: Box, inbox: str, ask, price_of, today: date | None = None, call=None) -> list[str]:
    """Find emails carrying a live code and run them. Returns the codes handled."""
    call = call or (lambda *a, **k: gateway.call("agentmail", *a, **k))
    today = today or datetime.now(timezone.utc).date()
    waiting = set(st.guest_codes("waiting"))
    if not waiting:
        return []
    done = []
    for m in call("GET", f"/v0/inboxes/{_q(inbox)}/messages?limit=30").get("messages", []):
        mid = m.get("message_id") or m.get("id")
        hit = [c for c in codes_in(m.get("subject") or "") if c in waiting]
        if not mid or not hit or st.mail_known(mid) or "received" not in (m.get("labels") or []):
            continue
        who = sender(m)
        st.mark_mail(mid, f"guest {hit[0]}")
        if st.guest_mail_today(who, today.isoformat()) >= PER_SENDER_PER_DAY:
            Session(st, hit[0]).save("done", summary="Daily limit reached for this address. Try again tomorrow.")
            continue
        st.guest_sender(hit[0], who, today.isoformat())
        try:
            handle(st, box, call, inbox, hit[0], m, ask, price_of, today)
        except Exception as e:  # the page must not hang on a failure
            Session(st, hit[0]).save("done", summary=f"Something went wrong ({e.__class__.__name__}). "
                                                     "Refresh for a new code and try again.")
        waiting.discard(hit[0])
        done.append(hit[0])
    return done
