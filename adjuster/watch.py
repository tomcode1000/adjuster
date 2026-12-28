"""The morning check: today's price for every watched order, and a claim pack the day it drops.

For each order still inside its window the agent reads today's price from the
store's own site. If it is below what was paid, it files a claim pack in Box
(Adjuster/Claims/<Store>-<order>/): a copy of the receipt, today's price as
read (JSON + screenshot), the policy sentence that makes it claimable and the
message to send. It never files with the store itself: the owner sends it.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

from . import gateway, policies, prices
from .box import ROOT_NAME, Box
from .intake import money, status_name
from .state import State


def decide(order: dict, today: date, now_cents: int | None) -> str:
    """claim / wait / closed / no-price for one watched order."""
    if today > date.fromisoformat(order["window_end"]):
        return "closed"
    if not now_cents:
        return "no-price"
    return "claim" if now_cents < order["price_paid_cents"] else "wait"


class PriceSource:
    """Reads today's price the right way for each store; one Target ad per run."""

    def __init__(self, fetch=prices.fetch, target_ad=prices.target_ad, costco_savings=prices.costco_savings,
                 today: date | None = None):
        self._fetch, self._target_ad, self._ad = fetch, target_ad, None
        self._costco_savings, self._sv = costco_savings, None
        self.today = (today or datetime.now(timezone.utc).date()).isoformat()

    def __call__(self, order: dict) -> tuple[prices.Price, dict]:
        url = order["url"]
        if order["store"] == "target":
            if self._ad is None:
                self._ad = self._target_ad() or {}
            c, title, entry = prices.from_target_ad(self._ad, prices.tcin(url))
            return prices.Price(url=url, cents=c, source="target-weekly-ad" if c else "", title=title), \
                {"weekly_ad": self._ad.get("promotion_id"), "ad_entry": entry}
        pr = self._fetch(url)
        if order["store"] == "costco":
            return self._costco(order, pr)
        return pr, {}

    def _costco(self, order: dict, pr: prices.Price) -> tuple[prices.Price, dict]:
        """Costco's product data shows the price before an instant saving (the Derry
        sectional: $1,899.99 on the page, "$1,399.99 after $500 off" on the sale list),
        and its sale list shows warehouse prices. So today's online price is: the list's
        own price for an online-only item; else the page price minus the saving; else,
        when the page won't answer, what was paid minus the saving if it was bought
        before the sale began."""
        if self._sv is None:
            self._sv = self._costco_savings() or {}
        tile, title, entry = prices.from_costco_savings(self._sv, prices.costco_product_id(order["url"]))
        valid, off, ch = entry.get("valid"), entry.get("discount_cents"), entry.get("channels", [])
        if not (off and valid and valid[0] <= self.today <= valid[1] and "online" in ch):
            return pr, {}
        m = prices.money
        if tile and ch == ["online"]:
            cents, basis = tile, f"Costco's sale list: {m(tile)} after {m(off)} off, online only, until {valid[1]}"
        elif pr.cents:
            cents, basis = pr.cents - off, (f"the page's {m(pr.cents)} minus the {m(off)} instant saving on "
                                            f"Costco's sale list, until {valid[1]}")
        elif order["bought"] < valid[0]:
            cents, basis = order["price_paid_cents"] - off, (f"bought {order['bought']}, before the {m(off)} off "
                                                              f"(warehouse and online) began on {valid[0]}")
        else:
            return pr, {}
        return prices.Price(url=order["url"], cents=cents, source="costco-sale-list", title=pr.title or title,
                            in_stock=pr.in_stock, status=pr.status, screenshot=pr.screenshot), \
            {"product_page_status": pr.status, "product_page_cents": pr.cents, "savings_entry": entry,
             "sale_ends": valid[1], "basis": basis}


def last_day(order: dict, extra: dict) -> str:
    """The policy window, cut short by the sale's end where the store requires
    the claim during the promotion (Costco)."""
    end = order["window_end"]
    return min(end, extra["sale_ends"]) if extra.get("sale_ends") else end


def claim_text(order: dict, p: policies.Policy, pr: prices.Price, today: date, extra: dict | None = None) -> str:
    extra = extra or {}
    paid, now = order["price_paid_cents"], pr.cents
    rule, rule_src = p.rule_for(date.fromisoformat(order["bought"]))
    where = p.claim_channels or {}
    lines = [
        f"Adjuster claim pack — {today.isoformat()}", "",
        f"{order['item'] or 'Item'}",
        f"{p.name} order {order['order_no']}, bought {order['bought']} for {money(paid)}.",
        f"Today {p.name} sells it for {money(now)} ({pr.source}, read {pr.fetched_at}).",
        *([f"How: {extra['basis']}."] if extra.get("basis") else []),
        f"Difference to claim: {money(paid - now)}. Last day to claim: {last_day(order, extra)}.", "",
        "Why it is claimable",
        f"\"{rule}\"" if rule else "See the policy page below.",
    ]
    if p.promo_rule:
        lines += [f"\"{p.promo_rule}\""]
    lines += [f"Policy: {rule_src}", "", "Where to claim"]
    lines += [f"- {k}: {v}" for k, v in where.items()] or [f"- {p.claim_url}"]
    lines += ["", "Message to send (copy and paste)",
              f"Hello, I bought {order['item'] or 'an item'} (order {order['order_no']}) on {order['bought']} "
              f"for {money(paid)}. It is now {money(now)} on {pr.url}. Under your price adjustment "
              f"policy I'd like the {money(paid - now)} difference refunded to my original payment. "
              "My receipt and a screenshot of today's price are attached. Thank you."]
    return "\n".join(lines) + "\n"


def file_claim(box: Box, st: State, order: dict, p: policies.Policy, pr: prices.Price, extra: dict,
               today: date) -> dict:
    root = box.ensure_path(ROOT_NAME)
    claims = box.ensure_folder("Claims", root)
    folder = box.ensure_folder(f"{p.name}-{order['order_no']}", claims)
    files = []
    if order.get("receipt_file_id"):
        files.append(box.upload(folder, order["receipt_name"], box.download(order["receipt_file_id"])))
    record = {"order": {k: order[k] for k in ("store", "item", "order_no", "price_paid_cents", "bought",
                                              "window_end", "url")},
              "price_today": pr.as_dict(), **extra}
    files.append(box.upload(folder, f"price-{today.isoformat()}.json",
                            json.dumps(record, indent=2).encode(), "application/json"))
    if pr.screenshot:
        files.append(box.upload(folder, f"price-{today.isoformat()}.png", pr.screenshot, "image/png"))
    text = claim_text(order, p, pr, today, extra)
    files.append(box.upload(folder, "claim.txt", text.encode()))
    for f in files:
        st.mark_file(f["id"], f["name"], "agent", "claim")
    return {"folder_id": folder, "folder_url": box.folder_url(folder), "files": files, "text": text,
            "last_day": last_day(order, extra)}


def status_note(order: dict, p: policies.Policy, pr: prices.Price | None, result: str, today: date,
                claim_url: str = "", by: str = "") -> str:
    lines = [f"Adjuster — {today.isoformat()}", ""]
    if result == "claim":
        lines += [f"Price dropped: {order['item']} is {money(pr.cents)} today; you paid "
                  f"{money(order['price_paid_cents'])}.",
                  f"That's {money(order['price_paid_cents'] - pr.cents)} back if you claim by {by or order['window_end']}.",
                  f"Your claim pack (receipt, today's price, policy line, message): {claim_url}"]
    else:
        lines += [f"{order['item']}: the {p.name} window closed on {order['window_end']} with no lower price seen. "
                  "Not watching any more."]
    return "\n".join(lines) + f"\n\nPolicy: {p.source_url}\n"


def run(box: Box | None = None, st: State | None = None, today: date | None = None, price_of=None,
        notify=None, only: set[int] | None = None) -> dict:
    """Check every watched order (the 7am run), or only the orders in `only`
    (the first check of a receipt that just arrived)."""
    box, st = box or Box(), st or State()
    today = today or datetime.now(timezone.utc).date()
    price_of = price_of or PriceSource()
    table = policies.load()
    out = []
    receipts = None
    for order in st.orders("watching"):
        if only is not None and order["id"] not in only:
            continue
        p = table.get(order["store"])
        if not p:
            continue
        if st.checked(order["id"], today.isoformat()):
            out.append({"order_id": order["id"], "result": "already checked today"})
            continue
        pr, extra = None, {}
        if today <= date.fromisoformat(order["window_end"]):
            try:
                pr, extra = price_of(order)
            except Exception as e:  # a page that fails to load is a day without a price, not a crash
                pr = prices.Price(url=order["url"], cents=None, source="", title=f"error: {str(e)[:120]}")
        result = decide(order, today, pr.cents if pr else None)
        st.add_check(order["id"], today.isoformat(), pr.cents if pr else None, pr.source if pr else "", result)
        row = {"order_id": order["id"], "store": order["store"], "item": order["item"], "result": result,
               "paid": money(order["price_paid_cents"]), "today": money(pr.cents) if pr and pr.cents else None}
        if result in ("claim", "closed"):
            receipts = receipts or box.ensure_folder("Receipts", box.ensure_path(ROOT_NAME))
            claim = file_claim(box, st, order, p, pr, extra, today) if result == "claim" else {}
            status = "claim-ready" if result == "claim" else "closed"
            st.update_order(order["id"], status=status)
            seq = st.order(order["id"])["status_seq"]
            up = box.upload(receipts, status_name(order["receipt_name"], seq, status),
                            status_note(order, p, pr, result, today, claim.get("folder_url", ""),
                                        last_day(order, extra)).encode())
            st.mark_file(up["id"], up["name"], "agent", "status")
            row.update(claim={k: v for k, v in claim.items() if k != "text"}, status_file=up)
            if result == "claim" and notify:
                try:
                    row["notified"] = notify(order, p, pr, claim)
                except Exception as e:  # the claim pack is in Box either way; a failed email is reported, not fatal
                    row["notified"] = {"error": str(e)[:200]}
        out.append(row)
    return {"today": today.isoformat(), "checked": out}


def mail_owners(owners, inbox: str, call=None):
    """The notify hook: email each owner from the agent's own inbox the day a claim is ready."""
    from .intake import _q, nice
    call = call or (lambda *a, **k: gateway.call("agentmail", *a, **k))

    def send(order, p, pr, claim) -> dict:
        back = money(order["price_paid_cents"] - pr.cents)
        subject = f"{back} back: {order['item']} ({p.name}), claim by {nice(claim['last_day'])}"
        text = (f"The price dropped on something you bought.\n\n"
                f"{order['item']}: you paid {money(order['price_paid_cents'])}; {p.name} sells it for "
                f"{money(pr.cents)} today. That's {back} back if you claim by {nice(claim['last_day'])}.\n\n"
                f"Your claim pack in Box (receipt, today's price, policy line): {claim['folder_url']}\n\n"
                f"----\n{claim['text']}")
        sent = []
        for to in owners:
            r = call("POST", f"/v0/inboxes/{_q(inbox)}/messages/send", body={"to": to, "subject": subject, "text": text})
            sent.append((r or {}).get("message_id", ""))
        return {"to": len(sent), "subject": subject, "message_ids": sent}
    return send
