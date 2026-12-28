"""Store price-adjustment policies and window maths."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlparse

TABLE = Path(__file__).resolve().parent.parent / "policies" / "retailers.json"


@dataclass(frozen=True)
class Policy:
    key: str
    name: str
    domains: tuple[str, ...]
    window_days: int
    channel: str
    claim_url: str
    exclusions: tuple[str, ...]
    source_url: str
    holiday: dict | None = None
    window_from: str = "purchase"
    quote: str = ""
    promo_rule: str = ""
    claim_channels: dict | None = None

    def rule_for(self, bought: date) -> tuple[str, str]:
        """The policy sentence that applies to this purchase, and where it was read."""
        h = self.holiday
        if h and date.fromisoformat(h["bought_from"]) <= bought <= date.fromisoformat(h["bought_to"]):
            return h.get("quote", ""), h.get("source_url", self.source_url)
        return self.quote, self.source_url

    def window_end(self, bought: date, delivered: date | None = None) -> date:
        """Last day a claim is accepted; counts from delivery when the store does.

        A holiday rule replaces the normal window for purchases inside it
        (Target 2026: bought Nov 1 - Dec 24, the drop must come by Dec 24)."""
        h = self.holiday
        if h and date.fromisoformat(h["bought_from"]) <= bought <= date.fromisoformat(h["bought_to"]):
            return date.fromisoformat(h["claim_by"])
        by_delivery = self.window_from == "purchase_or_delivery"
        start = delivered if by_delivery and delivered and delivered > bought else bought
        return start + timedelta(days=self.window_days)

    def is_open(self, bought: date, today: date, delivered: date | None = None) -> bool:
        return bought <= today <= self.window_end(bought, delivered)

    def owns(self, url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        return any(host == d or host.endswith("." + d) for d in self.domains)


def load(path: Path = TABLE) -> dict[str, Policy]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {k: Policy(key=k, name=v["name"], domains=tuple(v["domains"]),
                      window_days=int(v["window_days"]), channel=v["channel"],
                      claim_url=v["claim_url"], exclusions=tuple(v["exclusions"]),
                      source_url=v["source_url"], holiday=v.get("holiday"),
                      window_from=v.get("window_from", "purchase"), quote=v.get("quote", ""),
                      promo_rule=v.get("promo_rule", ""), claim_channels=v.get("claim_channels"))
            for k, v in raw.items()}


def _norm(name: str | None) -> str:
    """'The Home Depot' -> 'homedepot'; 'COSTCO WHOLESALE' -> 'costcowholesale'."""
    s = (name or "").strip().lower()
    s = s[4:] if s.startswith("the ") else s
    return re.sub(r"[^a-z0-9]", "", s)


def match(store: str, url: str = "", table: dict[str, Policy] | None = None) -> Policy | None:
    """Find the policy by store name, falling back to the product URL's domain."""
    table = table or load()
    s = _norm(store)
    for p in table.values():
        names = {p.key, _norm(p.name)}
        if s and (s in names or any(s.startswith(n) for n in names)):
            return p
    for p in table.values():
        if url and p.owns(url):
            return p
    return None
