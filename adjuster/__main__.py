"""python -m adjuster intake | watch | daily | new | web

intake  read new receipts from Box and file status notes back
watch   check today's price for every watched order; file a claim pack on a drop
daily   intake, then watch (what the 7am wake-up runs)
new     intake, then a first price check of only the receipts that just arrived
        (what the every-10-minutes wake-up runs, so a new receipt gets an answer quickly)
web     the Sprite's website and the try-it API on port 8080
"""

from __future__ import annotations

import json
import sys

from . import intake, llm, watch
from .intake import nice
from .state import State


def describe(out: dict, kind: str) -> list[str]:
    """Plain lines for the activity page. No order numbers, no addresses."""
    lines = []
    it = out.get("intake") or {}
    ignored = sum(1 for f in it.get("forwarded", []) if f.get("result", "").startswith("ignored"))
    saved = sum(1 for f in it.get("forwarded", []) if f.get("result") == "saved")
    for r in it.get("processed", []):
        tail = {"watching": f"watching until {nice(r.get('window_end'))}",
                "needs-info": "missing " + ", ".join(r.get("missing") or []),
                "too-late": "window already closed", "unsupported": "not a store it watches",
                "unreadable": "couldn't read it"}.get(r["status"], r["status"])
        lines.append(f"New receipt in Box: {r.get('item') or r['file']}, {tail}.")
    if saved:
        lines.append(f"Saved {saved} forwarded order email{'s' * (saved > 1)} into Box.")
    if ignored:
        lines.append(f"Ignored {ignored} email{'s' * (ignored > 1)} not from the owner.")
    w = out.get("watch")
    if w is not None and kind == "morning":
        n = len(w["checked"])
        lines.append(f"Morning check: {n} order{'s' * (n != 1)}.")
    for c in (w or {}).get("checked", []):
        if c.get("result") == "already checked today":
            continue
        say = {"claim": f"price dropped to {c.get('today')} (paid {c.get('paid')}); claim pack filed in Box",
               "wait": f"{c.get('today')}, not below the {c.get('paid')} paid",
               "no-price": "the store's page didn't give a price; trying again next wake",
               "closed": "window closed, stopped watching"}.get(c["result"], c["result"])
        lines.append(f"{c['store'].title()} {c.get('item') or ''}: {say}.")
    return lines or ["Checked Box and the inbox. Nothing new."]


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "daily"
    if cmd == "web":
        from . import web
        web.serve()
        return 0
    if cmd not in ("intake", "watch", "daily", "new"):
        print(__doc__)
        return 2
    st = State()
    out = {}
    notify = watch.mail_owners(intake.OWNERS, intake.INBOX) if intake.OWNERS and intake.INBOX else None
    if cmd in ("intake", "daily", "new"):
        out["intake"] = intake.run(st=st, ask=llm.chat_json, mail=intake.mail_to_box)
    if cmd == "new":
        fresh = {r["order_id"] for r in out["intake"]["processed"] if r.get("status") == "watching"}
        if fresh:
            out["watch"] = watch.run(st=st, only=fresh, notify=notify)
    if cmd in ("watch", "daily"):
        out["watch"] = watch.run(st=st, notify=notify)
    kind = "morning" if cmd == "daily" else "wake"
    for line in describe(out, kind):
        st.log(kind, line)
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
