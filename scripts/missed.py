"""What Adjuster would have got back for you: Costco's own savings list, added up.

Costco's warehouse savings list (https://www.costco.com/o/-/warehouse-savings) says
"Valid 12/21/26 - 1/18/27". Every item on it went down on 21 Dec. Costco refunds
the difference for 30 days after purchase, so anyone who paid full price for
one of these items from 21 Nov to 20 Dec is owed that discount.

    python scripts/missed.py docs/runs/2026-12-27-costco-warehouse-savings.txt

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
        if not (off or save):
            continue  # "save $50 on each additional pair", percentages, rebates: not a fixed price drop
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


def money(c: int) -> str:
    return f"${c / 100:,.2f}"


if __name__ == "__main__":
    s = summary(Path(sys.argv[1]).read_text(encoding="utf-8"))
    for r in s["biggest"]:
        print(f"{money(r['off_cents']):>10}  {r['name'][:70]}  (item {r['item']})")
    print(f"\n{s['valid']}: {s['items']} items, {money(s['total_off_cents'])} off in total (one of each)")
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
