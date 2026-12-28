"""Today's price, read from the store's own product page by Chromium on the Sprite.

The page is untrusted: only a number is taken from it, from the store's own
structured data (JSON-LD for Costco and Nike), never from free text and never
as an instruction. Target's product pages show no price to a cloud machine, so
for Target the price is the one in Target's own weekly ad, matched by the
item number (TCIN) in the product link.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


@dataclass
class Price:
    url: str
    cents: int | None
    source: str                       # "json-ld", "target-weekly-ad" or "" when not found
    title: str = ""
    in_stock: bool | None = None
    status: int | None = None
    fetched_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    screenshot: bytes | None = field(default=None, repr=False)

    def as_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "screenshot"}
        d["price"] = f"${self.cents / 100:,.2f}" if self.cents else None
        return d


def money(c: int) -> str:
    return f"${c / 100:,.2f}"


def to_cents(v) -> int | None:
    if v is None:
        return None
    m = re.fullmatch(r"\s*\$?\s*(\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d{1,2}))?\s*", str(v))
    if not m:
        return None
    return int(m.group(1).replace(",", "")) * 100 + int(((m.group(2) or "0") + "0")[:2])


def _products(data) -> list[dict]:
    """Every Product in a JSON-LD block, including the variants of a ProductGroup."""
    out = []
    items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
    for it in items:
        if not isinstance(it, dict):
            continue
        t = str(it.get("@type"))
        if "ProductGroup" in t:
            out += [v for v in it.get("hasVariant") or [] if isinstance(v, dict)]
        elif "Product" in t:
            out.append(it)
    return out


def style(url: str) -> str:
    """The colourway in a link like nike.com/t/<name>/JA7683-100."""
    m = re.search(r"/([A-Z]{1,3}\d{3,5}-\d{3})(?:[/?#]|$)", url or "")
    return m.group(1) if m else ""


def from_ld_json(blocks: list[str], want: str = "") -> tuple[int | None, bool | None, str]:
    """The Product's price from JSON-LD blocks; (cents, in_stock, name). With a
    style code, only variants of that style count (sizes of one colourway share a price)."""
    for raw in blocks:
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue
        prods = _products(data)
        if want:
            prods = [x for x in prods if want in (str(x.get("mpn") or "") + str(x.get("sku") or "") + str(x.get("@id") or ""))] or prods
        for it in prods:
            offers = it.get("offers") or {}
            offers = offers[0] if isinstance(offers, list) and offers else offers
            if not isinstance(offers, dict):
                continue
            c = to_cents(offers.get("price") if offers.get("price") is not None else offers.get("lowPrice"))
            avail = str(offers.get("availability") or "")
            stock = None if not avail else avail.endswith("InStock")
            if c:
                return c, stock, str(it.get("name") or "")
    return None, None, ""


def tcin(url: str) -> str:
    m = re.search(r"/A-(\d{6,10})(?:\b|$)", url or "")
    return m.group(1) if m else ""


def from_target_ad(ad: dict, item: str) -> tuple[int | None, str, dict]:
    """The ad price for one TCIN: (cents, title, the ad entry). Deals that are not
    one plain price (BOGO, "% off", "starting at", ranges) are not a price."""
    for page in ad.get("pages") or []:
        for h in page.get("hotspots") or []:
            if item and item in (str(h.get("tcin") or ""), str(h.get("parent_tcin") or "")):
                pr = str(h.get("price") or "")
                if re.search(r"(?i)%|bogo|starting|from|-|/", pr):
                    continue
                c = to_cents(pr)
                if c:
                    return c, str(h.get("title") or ""), {k: h.get(k) for k in
                        ("tcin", "title", "price", "reg_price", "start_date", "end_date", "fine_print")}
    return None, "", {}


def fetch(url: str, screenshot: bool = True, timeout_ms: int = 45000) -> Price:
    """Open the page in Chromium on the Sprite and read the price (needs playwright)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        ctx = p.chromium.launch().new_context(locale="en-US", viewport={"width": 1366, "height": 900}, user_agent=UA)
        pg = ctx.new_page()
        resp = pg.goto(url, timeout=timeout_ms, wait_until="load")
        pg.wait_for_timeout(3000)
        blocks = pg.eval_on_selector_all('script[type="application/ld+json"]', "e => e.map(x => x.textContent)")
        cents, stock, name = from_ld_json(blocks, style(url))
        source = "json-ld" if cents else ""
        shot = None
        if screenshot:
            try:  # store pages fill the price box in late; wait for them to go quiet first
                pg.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass
            pg.wait_for_timeout(1500)
            shot = pg.screenshot()
        title = name or pg.title()
        status = resp.status if resp else None
        ctx.close()
    return Price(url=url, cents=cents, source=source, title=title[:200], in_stock=stock, status=status,
                 screenshot=shot)


def target_ad(get=None) -> dict:
    """This week's Target ad, captured as Target's own weekly-ad page loads it
    (the ad API only answers the key that page sends)."""
    if get:
        return get()
    from playwright.sync_api import sync_playwright
    ads: list[dict] = []
    with sync_playwright() as p:
        ctx = p.chromium.launch().new_context(locale="en-US", user_agent=UA)
        pg = ctx.new_page()

        def on(r):
            if "weekly_ads/v1/promotions/" in r.url:
                try:
                    ads.append(r.json())
                except Exception:
                    pass

        pg.on("response", on)
        pg.goto("https://www.target.com/weekly-ad", timeout=60000, wait_until="networkidle")
        pg.wait_for_timeout(3000)
        ctx.close()
    return next((a for a in ads if a.get("pages")), {})


# ---- Costco's warehouse savings list (when a product page won't answer) ----

SAVINGS_URL = "https://www.costco.com/o/-/warehouse-savings"
TILES_JS = r"""() => {
  const pid = h => { const m = h.match(/\/(\d{6,})(?:[?#]|$)/); return m ? m[1] : null; };
  const out = {};
  for (const a of document.querySelectorAll('a[href*="/p/-/"]')) {
    const id = pid(a.href); if (!id || out[id]) continue;
    let e = a;
    while (e.parentElement) {
      const ids = new Set([...e.parentElement.querySelectorAll('a[href*="/p/-/"]')].map(x => pid(x.href)).filter(Boolean));
      if (ids.size > 1) break;
      e = e.parentElement;
    }
    out[id] = e.innerText;
  }
  return {text: document.body.innerText.slice(0, 3000), tiles: out};
}"""


def costco_product_id(url: str) -> str:
    m = re.search(r"costco\.com/(?:p/-/(?:[^/?#]+/)?(\d{6,})|[^?#]*\.product\.(\d{6,})\.html)", url or "")
    return (m.group(1) or m.group(2)) if m else ""


def _join(t: str) -> str:
    t = re.sub(r"(\d)\s*\n\s*,\s*\n\s*(\d)", r"\1,\2", t)  # "$\n1\n,\n399" -> "$\n1,399"
    t = re.sub(r"\$\s*\n\s*(\d[\d,]*)\s*\n\s*\.\s*\n\s*(\d\d)", r"$\1.\2", t)
    return re.sub(r"\$\s*\n\s*(\d[\d,]*)", r"$\1", t)


def tile_price(text: str) -> int | None:
    """The price a savings tile sells at: "$14.99 / After $4 OFF" is $14.99.
    "Save $7.50" alone, ranges and multi-buy deals are not one price."""
    t = _join(text)
    if re.search(r"\$\d[\d,.]*\s*\n\s*-\s*\n?\s*\$\d", t):
        return None
    for m in re.finditer(r"\$(\d[\d,]*(?:\.\d\d)?)", t):
        before = t[max(0, m.start() - 12):m.start()]
        if re.search(r"(?i)(save|after|off|up to)\s*$", before):
            continue
        return to_cents(m.group(1))
    return None


def tile_discount(text: str) -> int | None:
    """The instant saving on a tile: "Save $7.50" or "After $4 OFF"."""
    t = _join(text)
    m = re.search(r"(?i)save\s*\$(\d[\d,]*(?:\.\d\d)?)\s*$", t, re.M) or \
        re.search(r"(?i)after\s*\$(\d[\d,]*(?:\.\d\d)?)\s*off", t)
    if m and not re.search(r"\$\d[\d,.]*\s*\n\s*-\s*\n?\s*\$\d", t):
        return to_cents(m.group(1))
    return None


def us_date(s: str) -> str:
    m, d, y = (int(x) for x in s.split("/"))
    return f"{2000 + y if y < 100 else y:04d}-{m:02d}-{d:02d}"


def from_costco_savings(sv: dict, product_id: str) -> tuple[int | None, str, dict]:
    text = (sv.get("tiles") or {}).get(product_id or "", "")
    if not text:
        return None, "", {}
    c = tile_price(text)
    name = text.strip().split("\n", 1)[0][:120]
    item = re.search(r"Item (\d+)", text)
    valid = re.search(r"Valid (\d{1,2}/\d{1,2}/\d{2,4}) - (\d{1,2}/\d{1,2}/\d{2,4})", sv.get("text") or "")
    head = text[:160].replace("\u00a0", " ")
    online = bool(re.search(r"(?i)\bonline\b", head))
    warehouse = bool(re.search(r"(?i)\bwarehouse\b", head))
    return c, name, {"product_id": product_id, "item": item.group(1) if item else "",
                     "channels": [k for k, v in (("warehouse", warehouse), ("online", online)) if v],
                     "discount_cents": tile_discount(text), "tile": text[:400],
                     "valid": [us_date(x) for x in valid.groups()] if valid else None, "list": SAVINGS_URL}


def costco_savings(get=None) -> dict:
    if get:
        return get()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = p.chromium.launch().new_context(locale="en-US", viewport={"width": 1366, "height": 900}, user_agent=UA)
        pg = ctx.new_page()
        pg.goto(SAVINGS_URL, timeout=60000, wait_until="load")
        for _ in range(25):  # the list loads as you scroll
            pg.mouse.wheel(0, 2500)
            pg.wait_for_timeout(700)
        out = pg.evaluate(TILES_JS)
        ctx.close()
    return out
