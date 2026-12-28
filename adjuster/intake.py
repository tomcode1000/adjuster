"""Intake: receipts in Box (and forwarded order emails) become watched orders.

On each wake the agent lists Adjuster/Receipts, reads every file it hasn't
seen, works out the store's price-adjustment window and files a status note
back beside the receipt. Box is never edited: each note is a new file.
"""

from __future__ import annotations

import os
import re
import subprocess
import urllib.parse
from datetime import date, datetime, timezone
from pathlib import PurePath

from . import gateway, policies, receipt
from .box import ROOT_NAME, Box
from .state import State

STATUS_MARK = ".status-"
OWNERS = tuple(a.strip().lower() for a in os.environ.get("ADJUSTER_OWNERS", "").split(",") if a.strip())
INBOX = os.environ.get("ADJUSTER_INBOX", "")


def nice(d: str) -> str:
    """2027-01-14 -> 14 Jan 2027, for anything a person reads."""
    try:
        x = date.fromisoformat(d)
    except (TypeError, ValueError):
        return d or ""
    return f"{x.day} {x:%b %Y}"


def money(c: int) -> str:
    return f"${c / 100:,.2f}"


def status_name(receipt_name: str, seq: int, status: str) -> str:
    return f"{PurePath(receipt_name).stem}{STATUS_MARK}{seq}-{status}.txt"


def note(order: dict, p: policies.Policy | None, today: date, missing: list[str] | None = None) -> str:
    s = order["status"]
    item = order.get("item") or "this purchase"
    lines = [f"Adjuster — {today.isoformat()}", ""]
    if s == "watching":
        days = (date.fromisoformat(order["window_end"]) - today).days
        lines += [f"Watching: {item}",
                  f"{p.name} order {order['order_no'] or '(no number)'}, paid {money(order['price_paid_cents'])} "
                  f"on {order['bought']}.",
                  f"{p.name} refunds the difference if the price drops within {p.window_days} days, "
                  f"so the window closes on {order['window_end']} ({days} days left).",
                  "I'll check the price every morning and file a claim here the day it drops."]
    elif s == "needs-info":
        lines += [f"I read this receipt but I'm missing: {', '.join(missing or [])}.",
                  "Drop a text file into Receipts with the order number and the missing line "
                  "(for example the product link), and I'll pick it up on my next check."]
    elif s == "too-late":
        lines += [f"{item}: the {p.name} price-adjustment window closed on {order['window_end']}, "
                  "so there is nothing to claim. Not watching."]
    elif s == "unsupported":
        lines += ["I don't know this store's price-adjustment policy yet, so I'm not watching it.",
                  "Stores I watch: " + ", ".join(q.name for q in policies.load().values()) + "."]
    else:
        lines += [f"I couldn't read this file: {order.get('error') or 'unknown problem'}.",
                  "A PDF, a photo, or the order email as text all work."]
    if p and s in ("watching", "too-late"):
        lines += ["", f"Policy: {p.source_url}"]
    return "\n".join(lines) + "\n"


def _decide(o: receipt.Order, today: date) -> tuple[str, policies.Policy | None, str, list[str]]:
    p = policies.load().get(o.store)
    if not p:
        return "unsupported", None, "", []
    missing = o.missing()
    if missing:
        return "needs-info", p, "", missing
    end = p.window_end(date.fromisoformat(o.bought),
                       date.fromisoformat(o.delivered) if o.delivered else None)
    return ("watching" if today <= end else "too-late"), p, end.isoformat(), []


def _merge(old: dict, new: receipt.Order) -> receipt.Order:
    """A follow-up note for an order the agent already knows fills its gaps."""
    m = receipt.Order(**{k: old.get(k) or "" for k in ("store", "item", "order_no", "bought", "delivered", "url")},
                      price_paid_cents=old.get("price_paid_cents") or 0, source="merged")
    for f in ("item", "price_paid_cents", "bought", "delivered", "url"):
        if not getattr(m, f) and getattr(new, f):
            setattr(m, f, getattr(new, f))
    return m


def process_file(box: Box, st: State, folder: str, f: dict, ask, today: date) -> dict:
    name = f["name"]
    try:
        text = receipt.extract_text(name, box.download(f["id"]))
        o = receipt.read(text, ask, today)
        err = "" if text.strip() else "no text found in it"
    except (receipt.UnreadableFile, subprocess.SubprocessError, OSError) as e:
        o, err = receipt.Order(), str(e)[:200] or e.__class__.__name__

    if err:
        order = {"status": "unreadable", "error": err}
        up = box.upload(folder, status_name(name, 1, "unreadable"), note(order, None, today).encode())
        st.mark_file(up["id"], up["name"], "agent", "status")
        st.mark_file(f["id"], name, "owner", "unreadable")
        return {"file": name, "status": "unreadable", "error": err}

    known = st.find_order(o.store, o.order_no)
    if known and known["status"] == "needs-info":
        o = _merge(known, o)
    status, p, end, missing = _decide(o, today)
    fields = dict(store=o.store, item=o.item, order_no=o.order_no, price_paid_cents=o.price_paid_cents,
                  bought=o.bought, delivered=o.delivered, window_end=end, url=o.url, status=status)
    if known and known["status"] == "needs-info":
        st.update_order(known["id"], **fields)
        oid = known["id"]
        receipt_name = known["receipt_name"]
    else:
        oid = st.add_order(receipt_file_id=f["id"], receipt_name=name, **fields)
        receipt_name = name
    order = st.order(oid)
    up = box.upload(folder, status_name(receipt_name, order["status_seq"], status),
                    note(order, p, today, missing).encode())
    st.mark_file(up["id"], up["name"], "agent", "status")
    st.mark_file(f["id"], name, "owner", status)
    return {"file": name, "order_id": oid, "status": status, "store": o.store, "item": o.item,
            "price_paid": money(o.price_paid_cents) if o.price_paid_cents else "",
            "window_end": end, "missing": missing, "read_by": o.source, "status_file": up}


def run(box: Box | None = None, st: State | None = None, ask=None, today: date | None = None,
        mail=None) -> dict:
    box, st = box or Box(), st or State()
    today = today or datetime.now(timezone.utc).date()
    root = box.ensure_path(ROOT_NAME)
    folder = box.ensure_folder("Receipts", root)
    forwarded = mail(box, st, folder, today) if mail else []
    results = []
    for f in box.list_items(folder):
        if f.get("type") != "file" or STATUS_MARK in f["name"] or st.file_known(f["id"]):
            continue
        results.append(process_file(box, st, folder, f, ask, today))
    return {"today": today.isoformat(), "receipts_folder": box.folder_url(folder),
            "forwarded": forwarded, "processed": results}


# ---------- forwarded order emails -> Box/Receipts ----------

def _q(s: str) -> str:
    return urllib.parse.quote(s, safe="")


ATTACHMENT_HOSTS = ("agentmail.to",)
MAX_ATTACHMENT = 5_000_000


def attachment(call, inbox: str, mid: str, aid: str, get=None) -> bytes:
    """AgentMail answers the attachment call with a note carrying a short-lived
    download link; the bytes are fetched from that link, and only from AgentMail's own CDN."""
    import json
    import urllib.request
    from urllib.parse import urlparse
    r = call("GET", f"/v0/inboxes/{_q(inbox)}/messages/{_q(mid)}/attachments/{_q(aid)}", raw=True)
    if not r[:1] == b"{":
        return r
    url = json.loads(r).get("download_url") or ""
    host = (urlparse(url).hostname or "").lower()
    if urlparse(url).scheme != "https" or not any(host == h or host.endswith("." + h) for h in ATTACHMENT_HOSTS):
        raise ValueError(f"attachment link not on AgentMail: {host or 'none'}")
    if get:
        return get(url)
    with urllib.request.urlopen(url, timeout=30) as resp:
        return resp.read(MAX_ATTACHMENT + 1)[:MAX_ATTACHMENT]


def sender(m: dict) -> str:
    raw = str(m.get("from") or "")
    hit = re.search(r"<([^>]+)>", raw)
    return (hit.group(1) if hit else raw).strip().lower()


def mail_to_box(box: Box, st: State, folder: str, today: date, inbox: str = INBOX,
                owners: tuple[str, ...] = OWNERS, call=None) -> list[dict]:
    """Save emails the owner forwards to the agent's inbox as receipts in Box.

    Only the owner's own addresses are accepted: anyone can email an inbox,
    and a stranger's "receipt" must never become a claim."""
    if not inbox:
        return []
    call = call or (lambda *a, **k: gateway.call("agentmail", *a, **k))
    out = []
    msgs = call("GET", f"/v0/inboxes/{_q(inbox)}/messages?limit=50").get("messages", [])
    for m in reversed(msgs):
        mid = m.get("message_id") or m.get("id")
        if not mid or st.mail_known(mid) or "received" not in (m.get("labels") or []):
            continue
        if re.search(r"\bADJ-[A-Z0-9]{4}\b", str(m.get("subject") or ""), re.I):
            continue  # a try-it email from the website: the guest flow answers it
        who = sender(m)
        if who not in owners:
            st.mark_mail(mid, "ignored: not the owner")
            out.append({"message": mid, "result": "ignored: not the owner"})
            continue
        full = call("GET", f"/v0/inboxes/{_q(inbox)}/messages/{_q(mid)}")
        body = full.get("text") or receipt.html_to_text(full.get("html") or "") or full.get("preview") or ""
        subj = re.sub(r"[^\w .-]+", "", str(full.get("subject") or "order"))[:60].strip() or "order"
        up = box.upload(folder, f"email-{today.isoformat()}-{subj}-{mid[-6:]}.txt".replace(" ", "-"),
                        f"Subject: {full.get('subject') or ''}\n\n{body}".encode())
        saved = [up["name"]]
        for a in full.get("attachments") or []:
            fn, aid = a.get("filename") or "", a.get("attachment_id") or ""
            if not aid or PurePath(fn.lower()).suffix not in (".pdf", *receipt.IMAGE_EXT):
                continue
            try:
                data = attachment(call, inbox, mid, aid)
                saved.append(box.upload(folder, f"email-{today.isoformat()}-{fn}", data,
                                        a.get("content_type") or "application/octet-stream")["name"])
            except (gateway.GatewayError, ValueError, OSError):
                pass
        st.mark_mail(mid, "saved")
        out.append({"message": mid, "result": "saved", "files": saved})
    return out
