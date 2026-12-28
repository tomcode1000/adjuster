"""Run Adjuster's reading of a receipt on your own computer: no Fly.io account, no connectors, no keys.

    python scripts/try_local.py web/samples/costco-sectional.txt          # read it + the store's rule
    python scripts/try_local.py web/samples/costco-sectional.txt --live   # + today's price on the store's own site

It is the agent's own code: the same receipt reader (plain code, no model), the same store rules from
policies/retailers.json and, with --live, the same price check the Sprite runs each morning (needs
`pip install playwright` and `python -m playwright install chromium`). An image receipt needs tesseract.
What it never does here: file in Box or send email; those go through the Sprite's connectors.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adjuster import guest, policies, receipt  # noqa: E402
from adjuster.prices import money  # noqa: E402


def answer(text: str, today: date, price_of=None) -> tuple[receipt.Order, str, str, dict | None]:
    """(order, status, last day, result or None when no price was checked)."""
    o = receipt.read(text, None, today)
    known = policies.match(o.store, o.url)
    o.store = known.key if known else o.store
    p = policies.load().get(o.store)
    end, status = "", "unsupported"
    if p:
        if o.missing():
            status = "needs-info"
        else:
            end = p.window_end(date.fromisoformat(o.bought),
                               date.fromisoformat(o.delivered) if o.delivered else None).isoformat()
            status = "watching" if today <= date.fromisoformat(end) else "too-late"
    if price_of is None and status == "watching":
        return o, status, end, None
    today_cents, src = None, ""
    if status == "watching":
        pr, _extra = price_of({"store": o.store, "url": o.url, "price_paid_cents": o.price_paid_cents,
                               "bought": o.bought, "window_end": end})
        today_cents, src = pr.cents, pr.source
    r = guest._result(o, p, status, end, today_cents, today)
    if src:
        r["source"] = src
    return o, status, end, r


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("receipt", help="a receipt file: .txt, .html, .pdf or an image")
    ap.add_argument("--live", action="store_true", help="also read today's price on the store's own site")
    ap.add_argument("--today", help="pretend today is this date (YYYY-MM-DD)")
    a = ap.parse_args(argv)
    f = Path(a.receipt)
    data = f.read_bytes()
    text = data.decode("utf-8", "replace") if f.suffix.lower() == ".txt" else receipt.extract_text(f.name, data)
    today = date.fromisoformat(a.today) if a.today else datetime.now(timezone.utc).date()
    price_of = None
    if a.live:
        from adjuster.watch import PriceSource
        price_of = PriceSource(today=today)

    o, status, end, r = answer(text, today, price_of)
    print(f"Read the receipt:  {(o.store or '?').title()}, {o.item or '?'}, paid "
          f"{money(o.price_paid_cents) if o.price_paid_cents else '?'}, on {o.bought or '?'}, order {o.order_no or '?'}")
    print(f"Product link:      {o.url or '?'}")
    p = policies.load().get(o.store)
    if p and end:
        print(f"Store's rule:      {p.name}, {p.window_days} days; claimable until {end} ({p.source_url})")
    if r is None:
        print("\nToday's price:     not checked. Add --live to read it on the store's own site.")
        return 0
    print()
    print(guest.reply_text(r, o).replace("See it on the page: the same code shows every step.\n", ""), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
