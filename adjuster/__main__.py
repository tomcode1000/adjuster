"""python -m adjuster intake | watch | daily

intake  read new receipts from Box and file status notes back
watch   check today's price for every watched order; file a claim pack on a drop
daily   intake, then watch (what the morning wake-up runs)
new     intake, then a first price check of only the receipts that just arrived
        (what the every-10-minutes wake-up runs, so a new receipt gets an answer quickly)
"""

from __future__ import annotations

import json
import sys

from . import intake, llm, watch


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "daily"
    out = {}
    if cmd in ("intake", "daily"):
        out["intake"] = intake.run(ask=llm.chat_json, mail=intake.mail_to_box)
    if cmd == "new":
        out["intake"] = intake.run(ask=llm.chat_json, mail=intake.mail_to_box)
        fresh = {r["order_id"] for r in out["intake"]["processed"] if r.get("status") == "watching"}
        if fresh:
            out["watch"] = watch.run(only=fresh)
    if cmd in ("watch", "daily"):
        out["watch"] = watch.run()
    if not out:
        print(__doc__)
        return 2
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
