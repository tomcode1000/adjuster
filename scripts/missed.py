"""What Adjuster would have got back for you: the stores' own sale lists, added up.

Costco's warehouse savings list (https://www.costco.com/o/-/warehouse-savings) says
"Valid 12/21/26 - 1/18/27". Every item on it went down on 21 Dec. Costco refunds
the difference for 30 days after purchase, so anyone who paid full price for
one of these items from 21 Nov to 20 Dec is owed that discount.

    python scripts/missed.py docs/runs/2026-12-27-costco-warehouse-savings.txt
    python scripts/missed.py docs/runs/2026-12-27-target-weekly-ad.json

Reads the page text saved by the Sprite and prints each item and the total.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MONEY = r"(\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d\d))?"


def cents(whole: str, frac: str | None) -> int:
    return int(whole.replace(",", "")) * 100 + int(frac or 0)


def join_prices(text: str) -> str:
    """The page splits '$9.99' over lines ('$', '9', '.', '99'); put it back together."""
    text = re.sub(r"\$\s*\n\s*(\d)", r"$\1", text)                          # "$" / "1"
    text = re.sub(r"\$(\d+)\s*\n\s*,\s*\n\s*(\d{3})", r"$\1,\2", text)          # "$1" / "," / "399"
    return re.sub(r"\$([\d,]+)\s*\n\s*\.\s*\n\s*(\d\d)", r"$\1.\2", text)     # "$1,399" / "." / "99"


def items(text: str) -> list[dict]:
    text = join_prices(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # Each item starts with its name, then its channel: "Warehouse", "Warehouse Only",
    # "Online Only", or "Warehouse / & / Online" (that "Online" is not a new item).
    chan = re.compile(r"(?i)(warehouse|online)([- ]only)?")
    starts = [i for i in range(1, len(lines)) if chan.fullmatch(lines[i]) and lines[i - 1] != "&"]
    out = []
    for n, idx in enumerate(starts):
        end = starts[n + 1] - 1 if n + 1 < len(starts) else len(lines)
        name = lines[idx - 1]
        body = "\n".join(lines[idx:end])
        off = re.search(rf"After \${MONEY} OFF", body)
        save = re.search(rf"(?m)^Save\s*\n?\s*\${MONEY}\s*$", body)
        if re.search(r"\$[\d,.]+\n-\n\$[\d,.]+", body):
            continue  # "Save $350 - $1,000" on a group of products: a range, not one item's drop
        if not (off or save):
            continue  # "save $50 on each additional pair", percentages, rebates, shop cards
        m = off or save
        after = re.search(rf"\${MONEY}\s*\n\s*After \$", body)
        item = re.search(r"Item (\d{5,})", body)
        out.append({
            "name": name,
            "item": item.group(1) if item else "item numbers vary",
            "off_cents": cents(m.group(1), m.group(2)),
            "price_after_cents": cents(after.group(1), after.group(2)) if after else None,
        })
    return out


def summary(text: str) -> dict:
    rows = items(text)
    valid = re.search(r"Valid (\d{1,2}/\d{1,2}/\d{2}) - (\d{1,2}/\d{1,2}/\d{2})", text)
    total = sum(r["off_cents"] for r in rows)
    top = sorted(rows, key=lambda r: -r["off_cents"])[:10]
    return {"valid": valid.group(0) if valid else "", "items": len(rows), "total_off_cents": total,
            "biggest": top, "rows": rows}


def target_items(ad: dict) -> list[dict]:
    """Target's weekly ad (api.target.com/weekly_ads/v1/promotions/<store>-<start date>).

    Counted: a named product with a regular price and a lower sale price.
    Not counted: % off, buy-one-get-one, 'starting at' prices, Circle offers, gift-card deals (Target
    won't price-match an item with a gift-card promotion)."""
    def num(s):
        m = re.search(r"(\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d\d))?", s or "")
        return cents(m.group(1), m.group(2)) if m else None
    out = []
    for page in ad.get("pages") or []:
        for h in page.get("hotspots") or []:
            price, reg = h.get("price") or "", h.get("reg_price") or ""
            fine = (h.get("fine_print") or "") + price + (h.get("price_qualifier") or "")
            r, p = num(reg), num(price)
            # "Starting at $199.99" is only the cheapest version's price, so the drop isn't one number
            if not (r and p and r > p) or "%" in price or "starting at" in price.lower() \
                    or "giftcard" in fine.lower().replace(" ", ""):
                continue
            out.append({"name": h.get("title") or "", "item": h.get("tcin") or "", "reg_cents": r,
                        "price_after_cents": p, "off_cents": r - p})
    return out


def target_summary(ad: dict) -> dict:
    rows = target_items(ad)
    start = (ad.get("promotion_id") or "").rsplit("-", 1)[-1]
    return {"ad": ad.get("promotion_id"), "starts": f"{start[:4]}-{start[4:6]}-{start[6:]}" if len(start) == 8 else "",
            "items": len(rows), "total_off_cents": sum(r["off_cents"] for r in rows),
            "biggest": sorted(rows, key=lambda r: -r["off_cents"])[:10], "rows": rows}


def money(c: int) -> str:
    return f"${c / 100:,.2f}"


if __name__ == "__main__":
    src = Path(sys.argv[1])
    s = target_summary(json.loads(src.read_text(encoding="utf-8"))) if src.suffix == ".json" else \
        summary(src.read_text(encoding="utf-8"))
    s.setdefault("valid", f"Target ad {s.get('ad')} from {s.get('starts')}")
    for r in s["biggest"]:
        print(f"{money(r['off_cents']):>10}  {r['name'][:70]}  (item {r['item']})")
    print(f"\n{s['valid']}: {s['items']} items, {money(s['total_off_cents'])} off in total (one of each)")
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
