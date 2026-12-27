"""Save the stores' own sale lists, read by Chromium on the Sprite.

    python3 scripts/fetch_sales.py docs/runs          # on the Sprite (needs playwright + chromium)

Writes <date>-costco-warehouse-savings.txt / .png and <date>-target-weekly-ad.json.
scripts/missed.py then adds them up; it needs no network.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def main(out: Path) -> None:
    day = datetime.now(timezone.utc).date().isoformat()
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch().new_context(locale="en-US", viewport={"width": 1366, "height": 900}, user_agent=UA)

        # Costco: the warehouse savings list linked from costco.com's header ("Valid <from> - <to>")
        pg = ctx.new_page()
        pg.goto("https://www.costco.com/o/-/warehouse-savings", timeout=60000, wait_until="load")
        for _ in range(25):  # the list loads as you scroll
            pg.mouse.wheel(0, 2500)
            pg.wait_for_timeout(900)
        (out / f"{day}-costco-warehouse-savings.txt").write_text(pg.inner_text("body"), encoding="utf-8")
        pg.screenshot(path=str(out / f"{day}-costco-warehouse-savings.png"))
        pg.close()

        # Target: the weekly ad page loads its offers from api.target.com/weekly_ads/v1/promotions/<store>-<start>
        ads: list[dict] = []
        pg = ctx.new_page()
        pg.on("response", lambda r: ads.append(r.json()) if "weekly_ads/v1/promotions/" in r.url else None)
        pg.goto("https://www.target.com/weekly-ad", timeout=60000, wait_until="networkidle")
        pg.wait_for_timeout(3000)
        if ads:
            (out / f"{day}-target-weekly-ad.json").write_text(json.dumps(ads[0]), encoding="utf-8")
        pg.close()
    print("saved to", out)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "docs/runs"))
